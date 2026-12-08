"""Crash-recoverable queue for observations awaiting the main journal."""

import json
import hashlib
import os
from pathlib import Path
import sqlite3
import stat


DEFAULT_MAX_ROWS = 10_000
DEFAULT_MAX_BYTES = 64 * 1024 * 1024
MAX_RECORD_BYTES = 256 * 1024
OBSERVATION_FIELDS = (
    'scope', 'message_id', 'text', 'author', 'source_time', 'source',
    'identity', 'observed_at',
)
OPTIONAL_FIELDS = ('accessible_details',)


class SpoolError(RuntimeError):
    """Base error for queue storage and capacity failures."""


class SpoolFull(SpoolError):
    """The bounded spool cannot retain the complete incoming batch."""


def _normalized_record(record):
    if (not isinstance(record, dict)
            or set(record) - (set(OBSERVATION_FIELDS) | set(OPTIONAL_FIELDS))
            or not set(OBSERVATION_FIELDS).issubset(record)
            or any(not isinstance(record[key], str) for key in OBSERVATION_FIELDS)):
        raise ValueError('invalid pending observation fields')
    normalized = {key: record[key] for key in OBSERVATION_FIELDS}
    if 'accessible_details' in record:
        details = record['accessible_details']
        if details is not None and not isinstance(details, (dict, str)):
            raise ValueError('invalid pending accessible details')
        normalized['accessible_details'] = details
    payload = json.dumps(normalized, ensure_ascii=True, separators=(',', ':'),
                         allow_nan=False)
    size = len(payload.encode('utf-8'))
    if size > MAX_RECORD_BYTES:
        raise ValueError('pending observation exceeds the spool record limit')
    state = dict(normalized)
    state.pop('observed_at', None)
    fingerprint = hashlib.sha256(json.dumps(state, ensure_ascii=True, sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()
    return normalized, payload, size, fingerprint


class ObservationSpool:
    """Private, bounded, ordered queue with an explicit acknowledge step.

    Callers enqueue the entire captured batch before writing any row to the
    journal. A row stays here until its journal write succeeds, making a crash
    between the write and acknowledgement safe to replay.
    """

    def __init__(self, path, *, max_rows=DEFAULT_MAX_ROWS,
                 max_bytes=DEFAULT_MAX_BYTES):
        self.path = Path(path)
        self.max_rows = int(max_rows)
        self.max_bytes = int(max_bytes)
        if self.max_rows < 1 or self.max_bytes < 1:
            raise ValueError('spool capacity must be positive')
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path.parent.chmod(0o700)
        flags = os.O_CREAT | os.O_RDWR
        if hasattr(os, 'O_NOFOLLOW'):
            flags |= os.O_NOFOLLOW
        fd = os.open(self.path, flags, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                raise SpoolError('spool path is not a regular file')
            if hasattr(os, 'getuid') and info.st_uid != os.getuid():
                raise SpoolError('spool file is not owned by the current user')
            if hasattr(os, 'fchmod'):
                os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
        self.connection = sqlite3.connect(self.path, timeout=5.0)
        try:
            self.connection.execute('PRAGMA journal_mode=DELETE')
            self.connection.execute('PRAGMA synchronous=FULL')
            self.connection.execute('PRAGMA trusted_schema=OFF')
            self.connection.execute('''CREATE TABLE IF NOT EXISTS pending_observations (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                scope TEXT NOT NULL,
                message_id TEXT NOT NULL,
                state_hash TEXT NOT NULL,
                payload TEXT NOT NULL,
                payload_bytes INTEGER NOT NULL CHECK(payload_bytes > 0))''')
            self.connection.execute('CREATE INDEX IF NOT EXISTS pending_order ON pending_observations(sequence)')
            columns = {row[1] for row in self.connection.execute(
                'PRAGMA table_info(pending_observations)')}
            # Accept a spool created by an earlier development build and add
            # only spool-local metadata; the main journal schema is untouched.
            for name in ('scope', 'message_id', 'state_hash'):
                if name not in columns:
                    self.connection.execute(
                        f"ALTER TABLE pending_observations ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
            self._backfill_state_keys()
            self.connection.commit()
            self.path.chmod(0o600)
            self._integrity_check()
        except Exception:
            self.connection.close()
            raise

    def _integrity_check(self):
        result = self.connection.execute('PRAGMA quick_check').fetchone()
        if result is None or result[0] != 'ok':
            raise SpoolError('spool database failed its integrity check')

    def _backfill_state_keys(self):
        rows = self.connection.execute('''SELECT sequence, payload FROM pending_observations
            WHERE scope='' OR message_id='' OR state_hash='' ''').fetchall()
        for sequence, payload in rows:
            try:
                record, _, _, fingerprint = _normalized_record(json.loads(payload))
            except (TypeError, ValueError, json.JSONDecodeError) as error:
                raise SpoolError('spool contains an invalid pending observation') from error
            self.connection.execute('''UPDATE pending_observations SET scope=?, message_id=?,
                state_hash=? WHERE sequence=?''',
                (record['scope'], record['message_id'], fingerprint, sequence))

    def __len__(self):
        row = self.connection.execute('SELECT COUNT(*) FROM pending_observations').fetchone()
        return int(row[0])

    def __bool__(self):
        return len(self) > 0

    def enqueue_many(self, records):
        """Atomically persist every row in a capture snapshot or persist none."""
        prepared = [_normalized_record(record) for record in records]
        if not prepared:
            return 0
        with self.connection:
            self.connection.execute('BEGIN IMMEDIATE')
            retained = []
            latest = {}
            for record, payload, size, fingerprint in prepared:
                key = (record['scope'], record['message_id'])
                if key not in latest:
                    row = self.connection.execute('''SELECT state_hash FROM pending_observations
                        WHERE scope=? AND message_id=? ORDER BY sequence DESC LIMIT 1''', key).fetchone()
                    latest[key] = row[0] if row else None
                if latest[key] == fingerprint:
                    continue
                latest[key] = fingerprint
                retained.append((record, payload, size, fingerprint))
            if not retained:
                return 0
            added_bytes = sum(item[2] for item in retained)
            count, current_bytes = self.connection.execute(
                'SELECT COUNT(*), COALESCE(SUM(payload_bytes), 0) FROM pending_observations'
            ).fetchone()
            if count + len(retained) > self.max_rows or current_bytes + added_bytes > self.max_bytes:
                raise SpoolFull('the pending observation queue is full')
            self.connection.executemany(
                '''INSERT INTO pending_observations(scope, message_id, state_hash, payload, payload_bytes)
                   VALUES (?,?,?,?,?)''',
                ((record['scope'], record['message_id'], fingerprint, payload, size)
                 for record, payload, size, fingerprint in retained))
        return len(retained)

    def peek(self):
        row = self.connection.execute(
            'SELECT sequence, payload FROM pending_observations ORDER BY sequence LIMIT 1'
        ).fetchone()
        if row is None:
            return None
        try:
            record = json.loads(row[1])
            normalized, _, _, _ = _normalized_record(record)
        except (TypeError, ValueError, json.JSONDecodeError) as error:
            raise SpoolError('spool contains an invalid pending observation') from error
        return int(row[0]), normalized

    def acknowledge(self, sequence):
        with self.connection:
            cursor = self.connection.execute(
                'DELETE FROM pending_observations WHERE sequence=?', (int(sequence),))
            if cursor.rowcount != 1:
                raise SpoolError('pending observation acknowledgement was not found')

    def clear(self):
        with self.connection:
            self.connection.execute('DELETE FROM pending_observations')

    def erase_history_atomically(self, journal):
        """Erase journal and pending rows in one SQLite multi-file transaction.

        The main journal schema remains unchanged. Both files use SQLite's
        rollback journal in the same private directory, allowing SQLite's
        super-journal protocol to commit or roll back the erase together.
        """
        from spellcursor.storage.journal import HISTORY_TABLES

        connection = journal.connection
        alias = 'spellcursor_pending_spool'
        attached = False
        try:
            connection.execute(f'ATTACH DATABASE ? AS {alias}', (str(self.path),))
            attached = True
            mode = connection.execute(f'PRAGMA {alias}.journal_mode').fetchone()
            main_mode = connection.execute('PRAGMA main.journal_mode').fetchone()
            if (mode is None or str(mode[0]).lower() != 'delete'
                    or main_mode is None or str(main_mode[0]).lower() != 'delete'):
                raise SpoolError('atomic erase requires SQLite rollback-journal mode')
            connection.execute(f'PRAGMA {alias}.synchronous=FULL')
            connection.execute('BEGIN IMMEDIATE')
            for table in HISTORY_TABLES:
                connection.execute(f'DELETE FROM main.{table}')
            connection.execute(f'DELETE FROM {alias}.pending_observations')
            connection.commit()
        except Exception:
            if connection.in_transaction:
                connection.rollback()
            raise
        finally:
            if attached:
                connection.execute(f'DETACH DATABASE {alias}')

    def close(self):
        self.connection.close()
