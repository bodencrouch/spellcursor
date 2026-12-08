"""Local, append-only observations. Source identities are opaque, never inferred."""

import base64
import csv
from datetime import datetime, timezone
import hashlib
import html
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import uuid

ANNOTATION_FIELDS = ('scope', 'message_id', 'basis_version_id', 'notes', 'analysis', 'focus', 'parked', 'updated_at')

FIELDS = ('version_id', 'scope', 'message_id', 'text', 'author', 'source_time',
          'source', 'identity', 'observed_at')
DETAIL_FIELD = 'accessible_details'
EMPTY_DETAILS = '{"items":[],"truncated":false}'
MAX_CAPTURE_PNG = 64 * 1024 * 1024
CAPTURE_SESSION_FIELDS = ('session_id', 'source', 'started_at', 'ended_at',
                          'last_checked_at', 'last_visible_at', 'scope', 'status',
                          'complete', 'visible_rows')
HISTORY_TABLES = ('message_tags', 'annotations', 'selection_versions', 'selections',
                  'current_observations', 'observation_details', 'observations',
                  'capture_evidence', 'capture_sessions')


def _capture_png(value):
    if not isinstance(value, bytes) or not 33 <= len(value) <= MAX_CAPTURE_PNG:
        raise ValueError('source crop must be a PNG no larger than 64 MiB')
    if value[:8] != b'\x89PNG\r\n\x1a\n' or value[12:16] != b'IHDR':
        raise ValueError('source crop is not a valid PNG image')
    width = int.from_bytes(value[16:20], 'big')
    height = int.from_bytes(value[20:24], 'big')
    if not width or not height or width * height > 100_000_000:
        raise ValueError('source crop dimensions are invalid or exceed 100 megapixels')
    return {'png': value, 'sha256': hashlib.sha256(value).hexdigest(),
            'width': width, 'height': height}


def _archive_capture_png(records):
    if not isinstance(records, list):
        raise ValueError('capture_evidence must be a list')
    seen = set()
    normalized = []
    for record in records:
        if (not isinstance(record, dict)
                or set(record) != {'scope', 'png_base64', 'sha256', 'width', 'height', 'captured_at'}
                or any(not isinstance(record[field], str) for field in ('scope', 'png_base64', 'sha256', 'captured_at'))
                or any(type(record[field]) is not int for field in ('width', 'height'))):
            raise ValueError('invalid capture evidence fields')
        scope = record['scope']
        if not scope or scope in seen or len(record['png_base64']) > (MAX_CAPTURE_PNG * 4 // 3 + 8):
            raise ValueError('empty, duplicate or oversized capture evidence')
        seen.add(scope)
        try:
            image = base64.b64decode(record['png_base64'], validate=True)
        except (ValueError, base64.binascii.Error) as error:
            raise ValueError('capture evidence is not valid base64') from error
        parsed = _capture_png(image)
        if (record['width'], record['height']) != (parsed['width'], parsed['height']) or record['sha256'] != parsed['sha256']:
            raise ValueError('capture evidence checksum or dimensions do not match')
        _observation_time(record['captured_at'])
        normalized.append({'scope': scope, **parsed, 'captured_at': record['captured_at']})
    return normalized


def _details_json(value):
    if value is None:
        return EMPTY_DETAILS
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as error:
            raise ValueError('accessible_details must be valid JSON') from error
    if (not isinstance(value, dict) or set(value) != {'items', 'truncated'}
            or type(value['truncated']) is not bool or not isinstance(value['items'], list)
            or len(value['items']) > 128):
        raise ValueError('accessible_details must contain bounded items and a completeness flag')
    items = []
    item_fields = {'role', 'name', 'description', 'text'}
    for item in value['items']:
        if (not isinstance(item, dict) or set(item) != item_fields
                or any(not isinstance(item[field], str) for field in item_fields)
                or len(item['role']) > 80 or len(item['name']) > 500
                or len(item['description']) > 1000 or len(item['text']) > 2000):
            raise ValueError('invalid accessible detail item')
        items.append({field: item[field] for field in ('role', 'name', 'description', 'text')})
    encoded = json.dumps({'items': items, 'truncated': value['truncated']},
                         ensure_ascii=False, separators=(',', ':'))
    if len(encoded.encode('utf-8')) > 65536:
        raise ValueError('accessible_details exceeds the 64 KiB per-message limit')
    return encoded


def _observation_time(value):
    try:
        result = datetime.fromisoformat(value)
        if result.tzinfo is None or result.utcoffset() is None:
            raise ValueError('timezone required')
        return result.astimezone(timezone.utc)
    except (ValueError, OverflowError) as error:
        raise ValueError('observed_at must be a valid timestamp with a timezone') from error


def _validate_capture_sessions(sessions):
    if not isinstance(sessions, list) or len(sessions) > 500:
        raise ValueError('capture_sessions must be a bounded list')
    normalized, seen = [], set()
    for item in sessions:
        if not isinstance(item, dict) or set(item) != set(CAPTURE_SESSION_FIELDS):
            raise ValueError('invalid capture session fields')
        if (any(not isinstance(item[key], str) for key in CAPTURE_SESSION_FIELDS[:-2])
                or type(item['complete']) is not bool or type(item['visible_rows']) is not int
                or item['visible_rows'] < 0 or item['visible_rows'] > 100_000):
            raise ValueError('invalid capture session values')
        if (not item['session_id'] or item['session_id'] in seen
                or len(item['session_id']) > 80 or not item['source']
                or len(item['source']) > 80 or len(item['scope']) > 1000
                or len(item['status']) > 240):
            raise ValueError('empty, duplicate or oversized capture session value')
        seen.add(item['session_id'])
        for key in ('started_at', 'ended_at', 'last_checked_at', 'last_visible_at'):
            if item[key]:
                _observation_time(item[key])
        normalized.append(dict(item))
    return normalized


def _validate_records(records):
    if not isinstance(records, list):
        raise ValueError('observations must be a list')
    seen = set()
    normalized = []
    for original in records:
        if not isinstance(original, dict) or set(original) not in (set(FIELDS), set(FIELDS) | {DETAIL_FIELD}):
            raise ValueError('invalid observation fields')
        record = dict(original)
        if any(not isinstance(record[field], str) for field in FIELDS):
            raise ValueError('observation fields must be strings')
        if DETAIL_FIELD in record:
            record[DETAIL_FIELD] = _details_json(record[DETAIL_FIELD])
        _observation_time(record['observed_at'])
        if not record['version_id'] or record['version_id'] in seen:
            raise ValueError('empty or duplicate version_id')
        seen.add(record['version_id'])
        normalized.append(record)
    return normalized


def normalized_tags(tags):
    if not isinstance(tags, list) or any(not isinstance(tag, str) for tag in tags):
        raise ValueError('tags must be a list of strings')
    unique = {}
    for tag in tags:
        tag = tag.strip()
        if tag:
            unique.setdefault(tag.lower(), tag)
    return list(unique.values())


def validate_annotations(records):
    if not isinstance(records, list):
        raise ValueError('annotations must be a list')
    seen = set()
    for record in records:
        if (not isinstance(record, dict) or set(record) != set(ANNOTATION_FIELDS) | {'tags'}
                or any(not isinstance(record[field], str) for field in ANNOTATION_FIELDS)):
            raise ValueError('invalid annotation fields')
        _observation_time(record['updated_at'])
        key = (record['scope'], record['message_id'])
        if not all(key) or not record['basis_version_id'] or key in seen:
            raise ValueError('invalid or duplicate annotation identity')
        seen.add(key)
        if record['tags'] != normalized_tags(record['tags']):
            raise ValueError('annotation tags must be trimmed and unique')
    return records


def export_records(records, format):
    """Export precisely the supplied records, in their supplied order."""
    records = _validate_records(list(records))
    format = format.lower()
    if format == 'json':
        version = 2 if any(DETAIL_FIELD in record for record in records) else 1
        return json.dumps({'schema_version': version, 'observations': records},
                          ensure_ascii=False, indent=2)
    if format == 'txt':
        return '\n'.join(record['text'] for record in records)
    if format == 'html':
        return '\n'.join('<p>' + html.escape(record['text']).replace('\n', '<br>') + '</p>'
                         for record in records)
    if format == 'csv':
        output = io.StringIO(newline='')
        writer = csv.writer(output)
        fields = (*FIELDS, DETAIL_FIELD) if any(DETAIL_FIELD in record for record in records) else FIELDS
        writer.writerow(fields)
        for record in records:
            # Spreadsheet applications can execute cells even after whitespace.
            writer.writerow("'" + value if value.lstrip().startswith(('=', '+', '-', '@'))
                            or value.startswith(('\t', '\r', '\n')) else value
                            for value in (record.get(field, '') for field in fields))
        return output.getvalue()
    raise ValueError('format must be txt, html, csv, or json')


class Journal:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        self.path.chmod(0o600)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.create_function('casefold', 1, str.casefold, deterministic=True)
        with self.connection:
            self.connection.execute('''CREATE TABLE IF NOT EXISTS observations (
                version_id TEXT PRIMARY KEY, scope TEXT NOT NULL, message_id TEXT NOT NULL,
                text TEXT NOT NULL, author TEXT NOT NULL, source_time TEXT NOT NULL,
                source TEXT NOT NULL, identity TEXT NOT NULL, observed_at TEXT NOT NULL)''')
            self.connection.execute('''CREATE TABLE IF NOT EXISTS observation_details (
                version_id TEXT PRIMARY KEY, accessible_details TEXT NOT NULL)''')
            self.connection.execute('''CREATE TABLE IF NOT EXISTS capture_evidence (
                scope TEXT PRIMARY KEY, png BLOB NOT NULL, sha256 TEXT NOT NULL,
                width INTEGER NOT NULL, height INTEGER NOT NULL, captured_at TEXT NOT NULL)''')
            self.connection.execute('''CREATE TABLE IF NOT EXISTS capture_sessions (
                session_id TEXT PRIMARY KEY, source TEXT NOT NULL, started_at TEXT NOT NULL,
                ended_at TEXT NOT NULL, last_checked_at TEXT NOT NULL, last_visible_at TEXT NOT NULL,
                scope TEXT NOT NULL, status TEXT NOT NULL, complete INTEGER NOT NULL,
                visible_rows INTEGER NOT NULL)''')
            self.connection.execute('CREATE INDEX IF NOT EXISTS capture_session_recency ON capture_sessions(started_at DESC)')
            self.connection.execute('CREATE INDEX IF NOT EXISTS observation_identity ON observations(scope, message_id)')
            self.connection.execute('''CREATE TABLE IF NOT EXISTS current_observations (
                scope TEXT NOT NULL, message_id TEXT NOT NULL, version_id TEXT NOT NULL,
                PRIMARY KEY(scope, message_id))''')
            self.connection.execute('''CREATE TABLE IF NOT EXISTS selections (
                scope TEXT NOT NULL, message_id TEXT NOT NULL, position INTEGER NOT NULL,
                PRIMARY KEY(scope, message_id))''')
            self.connection.execute('''CREATE TABLE IF NOT EXISTS selection_versions (
                scope TEXT NOT NULL, message_id TEXT NOT NULL, version_id TEXT NOT NULL,
                PRIMARY KEY(scope, message_id))''')
            self.connection.execute("""CREATE TABLE IF NOT EXISTS annotations (
                scope TEXT NOT NULL, message_id TEXT NOT NULL, basis_version_id TEXT NOT NULL,
                notes TEXT NOT NULL, analysis TEXT NOT NULL, focus TEXT NOT NULL, parked TEXT NOT NULL,
                updated_at TEXT NOT NULL, PRIMARY KEY(scope, message_id))""")
            self.connection.execute("""CREATE TABLE IF NOT EXISTS message_tags (
                scope TEXT NOT NULL, message_id TEXT NOT NULL, tag_key TEXT NOT NULL, label TEXT NOT NULL,
                PRIMARY KEY(scope, message_id, tag_key))""")

    def start_capture_session(self, source):
        if not isinstance(source, str) or not source or len(source) > 80:
            raise ValueError('capture source is invalid')
        now = datetime.now(timezone.utc).isoformat()
        session_id = str(uuid.uuid4())
        with self.connection:
            self.connection.execute('''UPDATE capture_sessions SET ended_at=?, last_checked_at=?,
                status='Interrupted by a later Spellcursor launch' WHERE ended_at='' ''', (now, now))
            self.connection.execute('''INSERT INTO capture_sessions VALUES (?,?,?,'',?,'','','Starting',0,0)''',
                                    (session_id, source, now, now))
            self.connection.execute('''DELETE FROM capture_sessions WHERE session_id NOT IN
                (SELECT session_id FROM capture_sessions ORDER BY started_at DESC LIMIT 500)''')
        return session_id

    def record_capture_status(self, session_id, *, status, scope='', complete=False, visible_rows=0):
        if (not isinstance(status, str) or len(status) > 240 or not isinstance(scope, str)
                or len(scope) > 1000 or type(complete) is not bool
                or type(visible_rows) is not int or not 0 <= visible_rows <= 100_000):
            raise ValueError('invalid capture status')
        now = datetime.now(timezone.utc).isoformat()
        with self.connection:
            current = self.connection.execute('''SELECT * FROM capture_sessions
                WHERE session_id=? AND ended_at='' ''', (session_id,)).fetchone()
            if current is None:
                return False
            elapsed = 16
            if current['last_checked_at']:
                elapsed = (datetime.fromisoformat(now)
                           - _observation_time(current['last_checked_at'])).total_seconds()
            changed = (current['status'], current['scope'], bool(current['complete']), current['visible_rows']) != (
                status, scope, complete, visible_rows)
            if changed or elapsed >= 15:
                last_visible = current['last_visible_at']
                if visible_rows and (not last_visible or elapsed >= 15 or changed):
                    last_visible = now
                self.connection.execute('''UPDATE capture_sessions SET last_checked_at=?,
                    last_visible_at=?, scope=?, status=?, complete=?, visible_rows=?
                    WHERE session_id=? AND ended_at='' ''',
                    (now, last_visible, scope, status, int(complete), visible_rows, session_id))
        return True

    def end_capture_session(self, session_id, status):
        if not isinstance(status, str) or not status or len(status) > 240:
            raise ValueError('capture session end status is invalid')
        now = datetime.now(timezone.utc).isoformat()
        with self.connection:
            self.connection.execute('''UPDATE capture_sessions SET ended_at=?, last_checked_at=?, status=?
                WHERE session_id=? AND ended_at='' ''', (now, now, status, session_id))

    def capture_sessions(self, limit=100):
        if type(limit) is not int or not 0 <= limit <= 500:
            raise ValueError('capture session limit must be between 0 and 500')
        return [dict(row) for row in self.connection.execute(
            'SELECT * FROM capture_sessions ORDER BY started_at DESC LIMIT ?', (limit,))]

    def erase_history(self):
        """Atomically erase all captured content, annotations, selections and coverage."""
        with self.connection:
            self.connection.execute('BEGIN IMMEDIATE')
            for table in HISTORY_TABLES:
                self.connection.execute(f'DELETE FROM {table}')

    def observe(self, scope, message_id, text, author='', source_time='',
                source='accessibility', identity='exact', observed_at=None, accessible_details=None):
        record = dict(zip(FIELDS, (str(uuid.uuid4()), scope, message_id, text, author,
                                  source_time, source, identity,
                                  datetime.now(timezone.utc).isoformat() if observed_at is None else observed_at)))
        details = _details_json(accessible_details)
        if details != EMPTY_DETAILS:
            record[DETAIL_FIELD] = details
        _validate_records([record])
        with self.connection:
            self.connection.execute('BEGIN IMMEDIATE')
            latest = self.latest(scope, [message_id])
            previous = latest[0] if latest else None
            if (previous and all(previous[field] == record[field] for field in FIELDS[1:-1])
                    and previous.get(DETAIL_FIELD, EMPTY_DETAILS) == details):
                record = previous
            else:
                self.connection.execute('INSERT INTO observations VALUES (?,?,?,?,?,?,?,?,?)',
                                        tuple(record[field] for field in FIELDS))
                if details != EMPTY_DETAILS:
                    self.connection.execute('INSERT INTO observation_details VALUES (?,?)',
                                            (record['version_id'], details))
            self.connection.execute('''INSERT INTO current_observations VALUES (?,?,?)
                ON CONFLICT(scope, message_id) DO UPDATE SET version_id=excluded.version_id''',
                (scope, message_id, record['version_id']))
        return record['version_id']

    def save_captured_rows(self, scope, rows, *, source, identity, observed_at=None,
                           source_crop_png=None):
        """Atomically retain reviewed rows, their optional pixels and empty notes."""
        if not isinstance(scope, str) or not scope or not isinstance(source, str) or not source:
            raise ValueError('capture scope and source must be nonempty strings')
        if not isinstance(identity, str) or not identity:
            raise ValueError('capture identity must be a nonempty string')
        crop = _capture_png(source_crop_png) if source_crop_png is not None else None
        if crop is not None and (source != 'screenshot-ocr' or identity != 'screenshot-crop-row'):
            raise ValueError('source image evidence is reserved for screenshot-scoped OCR rows')
        if not isinstance(rows, list) or not rows:
            raise ValueError('captured rows must be a nonempty list')
        stamp = datetime.now(timezone.utc).isoformat() if observed_at is None else observed_at
        records = []
        seen = set()
        for row in rows:
            if (not isinstance(row, dict) or not {'message_id', 'text'}.issubset(row)
                    or set(row) - {'message_id', 'text', DETAIL_FIELD}):
                raise ValueError('captured rows require message_id and text, with optional accessible details')
            message_id, text = row['message_id'], row['text']
            if not isinstance(message_id, str) or not message_id or not isinstance(text, str):
                raise ValueError('captured row identity and text must be strings')
            if message_id in seen:
                raise ValueError('captured row identities must be unique')
            seen.add(message_id)
            record = dict(version_id=str(uuid.uuid4()), scope=scope,
                message_id=message_id, text=text, author='', source_time='',
                source=source, identity=identity, observed_at=stamp)
            details = _details_json(row.get(DETAIL_FIELD))
            if details != EMPTY_DETAILS:
                record[DETAIL_FIELD] = details
            records.append(record)
        _validate_records(records)
        with self.connection:
            self.connection.execute('BEGIN IMMEDIATE')
            saved = []
            if crop is not None:
                existing_crop = self.connection.execute(
                    'SELECT sha256 FROM capture_evidence WHERE scope=?', (scope,)).fetchone()
                if existing_crop is not None and existing_crop['sha256'] != crop['sha256']:
                    raise ValueError('conflicting source image for this screenshot crop scope')
                if existing_crop is None:
                    self.connection.execute('INSERT INTO capture_evidence VALUES (?,?,?,?,?,?)',
                        (scope, crop['png'], crop['sha256'], crop['width'], crop['height'], stamp))
            for record in records:
                latest = self.latest(scope, [record['message_id']])
                previous = latest[0] if latest else None
                details = record.get(DETAIL_FIELD, EMPTY_DETAILS)
                if (previous and all(previous[field] == record[field] for field in FIELDS[1:-1])
                        and previous.get(DETAIL_FIELD, EMPTY_DETAILS) == details):
                    record = previous
                else:
                    self.connection.execute('INSERT INTO observations VALUES (?,?,?,?,?,?,?,?,?)',
                        tuple(record[field] for field in FIELDS))
                    if details != EMPTY_DETAILS:
                        self.connection.execute('INSERT INTO observation_details VALUES (?,?)',
                                                (record['version_id'], details))
                self.connection.execute('''INSERT INTO current_observations VALUES (?,?,?)
                    ON CONFLICT(scope, message_id) DO UPDATE SET version_id=excluded.version_id''',
                    (scope, record['message_id'], record['version_id']))
                if self.annotation(scope, record['message_id']) is None:
                    annotation = dict(scope=scope, message_id=record['message_id'],
                        basis_version_id=record['version_id'], notes='', analysis='',
                        focus='', parked='', updated_at=stamp, tags=[])
                    validate_annotations([annotation])
                    self._write_annotation(annotation)
                saved.append(record)
        return saved

    def capture_evidence(self, scope):
        row = self.connection.execute('SELECT * FROM capture_evidence WHERE scope=?', (scope,)).fetchone()
        return dict(row) if row is not None else None

    def capture_evidences(self, scopes=None):
        if scopes is None:
            rows = self.connection.execute('SELECT * FROM capture_evidence ORDER BY rowid')
        else:
            scopes = list(dict.fromkeys(scopes))
            if not scopes:
                return []
            placeholders = ','.join('?' for _ in scopes)
            rows = self.connection.execute(
                f'SELECT * FROM capture_evidence WHERE scope IN ({placeholders}) ORDER BY rowid', scopes)
        return [dict(row) for row in rows]

    def latest(self, scope, ids):
        """Last live observations in requested ID order, or newest imported history.

        Imports cannot supersede a live head. Import-only history uses timestamps
        and stored order on ties until the next live observation establishes a head.
        """
        result = []
        for message_id in dict.fromkeys(ids):
            latest = self.connection.execute('''SELECT observations.* FROM current_observations
                JOIN observations USING(version_id)
                WHERE current_observations.scope=? AND current_observations.message_id=?''',
                (scope, message_id)).fetchone()
            if latest is None:
                rows = self.connection.execute(
                    'SELECT rowid AS stored_order, * FROM observations WHERE scope=? AND message_id=?',
                    (scope, message_id))
                latest = max(rows, key=lambda row: (_observation_time(row['observed_at']),
                                                   row['stored_order']), default=None)
            if latest is not None:
                result.append(self._with_details([{field: latest[field] for field in FIELDS}])[0])
        return result

    def observations(self, scope=None, message_id=None, *, query='', limit=None, offset=0):
        filters, values = [], []
        for field, value in (('scope', scope), ('message_id', message_id)):
            if value is not None:
                filters.append(field + '=?')
                values.append(value)
        if query:
            # ponytail: literal substring search scans history; add an indexed search
            # representation if measured filter latency requires it.
            fields = " || char(10) || ".join(FIELDS)
            filters.append(f'instr(casefold({fields} || char(10) || coalesce((SELECT accessible_details FROM observation_details WHERE version_id=observations.version_id),\'\')), ?) > 0')
            values.append(query.casefold())
        if (limit is not None and (type(limit) is not int or limit < 0)) or type(offset) is not int or offset < 0:
            raise ValueError('limit and offset must be nonnegative integers')
        statement = 'SELECT * FROM observations'
        if filters:
            statement += ' WHERE ' + ' AND '.join(filters)
        statement += ' ORDER BY rowid'
        if limit is not None or offset:
            statement += ' LIMIT ? OFFSET ?'
            values.extend((-1 if limit is None else limit, offset))
        return self._with_details([dict(row) for row in self.connection.execute(statement, values)])

    def _with_details(self, records):
        by_id = {}
        ids = [record['version_id'] for record in records]
        for start in range(0, len(ids), 500):
            batch = ids[start:start+500]
            placeholders = ','.join('?' for _ in batch)
            for row in self.connection.execute(
                    f'SELECT version_id,accessible_details FROM observation_details WHERE version_id IN ({placeholders})',
                    batch):
                by_id[row['version_id']] = row['accessible_details']
        for record in records:
            if record['version_id'] in by_id:
                record[DETAIL_FIELD] = by_id[record['version_id']]
        return records

    def set_selected(self, scope, ids):
        ids = list(ids)
        if not isinstance(scope, str) or any(not isinstance(value, str) for value in ids):
            raise ValueError('selection scope and IDs must be strings')
        with self.connection:
            retained = {row['message_id']: row['version_id'] for row in self.connection.execute(
                'SELECT * FROM selection_versions WHERE scope=?', (scope,))}
            for record in self.latest(scope, [i for i in ids if i not in retained]):
                retained[record['message_id']] = record['version_id']
            self.connection.execute('DELETE FROM selection_versions WHERE scope=?', (scope,))
            self.connection.executemany('INSERT INTO selection_versions VALUES (?,?,?)',
                ((scope, i, retained[i]) for i in dict.fromkeys(ids) if i in retained))
            self.connection.execute('DELETE FROM selections WHERE scope=?', (scope,))
            self.connection.executemany('INSERT INTO selections VALUES (?,?,?)',
                                        ((scope, value, index) for index, value in enumerate(dict.fromkeys(ids))))

    def selected(self, scope):
        return [row[0] for row in self.connection.execute(
            'SELECT message_id FROM selections WHERE scope=? ORDER BY position', (scope,))]

    def versions(self, ids):
        records = []
        for version_id in dict.fromkeys(ids):
            row = self.connection.execute('SELECT * FROM observations WHERE version_id=?', (version_id,)).fetchone()
            if row is not None:
                records.append(dict(row))
        return self._with_details(records)

    def selected_records(self, scope):
        records = [dict(row) for row in self.connection.execute('''SELECT observations.* FROM selections
            JOIN selection_versions USING(scope, message_id)
            JOIN observations ON observations.version_id=selection_versions.version_id
            WHERE selections.scope=? ORDER BY selections.position''', (scope,))]
        return self._with_details(records)

    def annotation(self, scope, message_id):
        row = self.connection.execute('SELECT * FROM annotations WHERE scope=? AND message_id=?',
                                      (scope, message_id)).fetchone()
        if row is None:
            return None
        return {**dict(row), 'tags':[r[0] for r in self.connection.execute(
            'SELECT label FROM message_tags WHERE scope=? AND message_id=? ORDER BY rowid', (scope, message_id))]}

    def annotations(self, *, query='', tag='', limit=None, offset=0):
        if (limit is not None and (type(limit) is not int or limit < 0)) or type(offset) is not int or offset < 0:
            raise ValueError('limit and offset must be nonnegative integers')
        filters, values = [], []
        if tag:
            filters.append('EXISTS (SELECT 1 FROM message_tags t WHERE t.scope=a.scope AND t.message_id=a.message_id AND t.tag_key=?)')
            values.append(tag.strip().lower())
        if query:
            filters.append("instr(casefold(a.scope || char(10) || a.message_id || char(10) || a.notes || char(10) || a.analysis || char(10) || a.focus || char(10) || a.parked || char(10) || o.text || char(10) || o.author || char(10) || coalesce((SELECT group_concat(label, char(10)) FROM message_tags t WHERE t.scope=a.scope AND t.message_id=a.message_id),'')),?) > 0")
            values.append(query.casefold())
        statement = 'SELECT a.scope,a.message_id FROM annotations a JOIN observations o ON o.version_id=a.basis_version_id'
        if filters:
            statement += ' WHERE ' + ' AND '.join(filters)
        statement += ' ORDER BY a.updated_at DESC,a.scope,a.message_id'
        if limit is not None or offset:
            statement += ' LIMIT ? OFFSET ?'
            values.extend((-1 if limit is None else limit,offset))
        return [self.annotation(*row) for row in self.connection.execute(statement,values)]

    def _write_annotation(self, record):
        basis = self.versions([record['basis_version_id']])
        if not basis or (basis[0]['scope'],basis[0]['message_id']) != (record['scope'],record['message_id']):
            raise ValueError('annotation basis must be a captured version of the same message')
        self.connection.execute("""INSERT INTO annotations VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(scope,message_id) DO UPDATE SET basis_version_id=excluded.basis_version_id,
            notes=excluded.notes, analysis=excluded.analysis, focus=excluded.focus,
            parked=excluded.parked, updated_at=excluded.updated_at""", tuple(record[f] for f in ANNOTATION_FIELDS))
        self.connection.execute('DELETE FROM message_tags WHERE scope=? AND message_id=?', (record['scope'],record['message_id']))
        self.connection.executemany('INSERT INTO message_tags VALUES (?,?,?,?)',
            ((record['scope'],record['message_id'],tag.lower(),tag) for tag in record['tags']))

    def save_annotation(self, scope, message_id, basis_version_id, *, notes='', analysis='', focus='', parked='', tags=None, expected_updated_at=None):
        record = dict(zip(ANNOTATION_FIELDS,(scope,message_id,basis_version_id,notes,analysis,focus,parked,
                                            datetime.now(timezone.utc).isoformat())))
        record['tags'] = normalized_tags([] if tags is None else tags)
        validate_annotations([record])
        with self.connection:
            self.connection.execute('BEGIN IMMEDIATE')
            previous = self.annotation(scope, message_id)
            if expected_updated_at is not None and (previous['updated_at'] if previous else '') != expected_updated_at:
                raise ValueError('Note changed elsewhere; reopen it before saving. Your draft is preserved.')
            self._write_annotation(record)
        return record

    def export_archive(self):
        evidence = self.capture_evidences()
        sessions = [dict(item, complete=bool(item['complete']))
                    for item in self.capture_sessions(500)]
        version = 6 if evidence and sessions else 4 if evidence else 5 if sessions else 3
        archive = {'schema_version':version, 'observations':self.observations(),
                   'annotations':self.annotations()}
        if sessions:
            archive['capture_sessions'] = sessions
        if evidence:
            archive['capture_evidence'] = [dict(scope=item['scope'],
                png_base64=base64.b64encode(item['png']).decode('ascii'),
                sha256=item['sha256'], width=item['width'], height=item['height'],
                captured_at=item['captured_at']) for item in evidence]
        return json.dumps(archive, ensure_ascii=False, indent=2)

    def export_selection(self, records, *, include_annotations=False,
                          include_capture_evidence=False):
        """Export selected observations with separately identified private dependencies."""
        records = _validate_records(list(records))
        if not include_annotations and not include_capture_evidence:
            return export_records(records, 'json')
        archive = {'schema_version': 7, 'observations': records,
                   'related_versions': [], 'history_order': [],
                   'annotations': [], 'annotation_basis': []}
        identities = list(dict.fromkeys((item['scope'], item['message_id']) for item in records))
        if include_annotations or include_capture_evidence:
            selected_ids = {item['version_id'] for item in records}
            related = []
            for scope, message_id in identities:
                history = self.observations(scope, message_id)
                archive['history_order'].extend(item['version_id'] for item in history)
                related.extend(history)
            related = [item for item in related if item['version_id'] not in selected_ids]
            related_ids = {item['version_id'] for item in related}
            archive['related_versions'] = related
        if include_annotations:
            annotations = [self.annotation(scope, message_id) for scope, message_id in identities]
            annotations = [item for item in annotations if item is not None]
            basis_ids = [item['basis_version_id'] for item in annotations
                         if item['basis_version_id'] not in selected_ids | related_ids]
            archive['annotation_basis'] = self.versions(basis_ids)
            if len(archive['annotation_basis']) != len(set(basis_ids)):
                raise ValueError('a private note references a message version missing from local history')
            archive['annotations'] = annotations
        if include_capture_evidence:
            scopes = list(dict.fromkeys(scope for scope, _ in identities))
            evidence = self.capture_evidences(scopes)
            archive['capture_evidence'] = [dict(scope=item['scope'],
                png_base64=base64.b64encode(item['png']).decode('ascii'),
                sha256=item['sha256'], width=item['width'], height=item['height'],
                captured_at=item['captured_at']) for item in evidence]
        return json.dumps(archive, ensure_ascii=False, indent=2)

    def import_json(self, data):
        archive = json.loads(data)
        if not isinstance(archive, dict) or type(archive.get('schema_version')) is not int:
            raise ValueError('unsupported journal archive schema')
        version = archive['schema_version']
        keys = set(archive)
        valid_shape = ((version == 1 and keys == {'schema_version','observations'})
                       or (version == 2 and keys in ({'schema_version','observations'},
                                                     {'schema_version','observations','annotations'}))
                       or (version == 3 and keys == {'schema_version','observations','annotations'})
                       or (version == 4 and keys == {'schema_version','observations','annotations','capture_evidence'})
                       or (version == 5 and keys == {'schema_version','observations','annotations','capture_sessions'})
                       or (version == 6 and keys == {'schema_version','observations','annotations',
                                                     'capture_sessions','capture_evidence'})
                       or (version == 7 and keys in (
                           {'schema_version','observations','related_versions','history_order','annotations','annotation_basis'},
                           {'schema_version','observations','related_versions','history_order','annotations','annotation_basis','capture_evidence'})))
        if not valid_shape:
            raise ValueError('unsupported journal archive schema')
        records = _validate_records(archive['observations'])
        related_versions = _validate_records(archive.get('related_versions', []))
        annotation_basis = _validate_records(archive.get('annotation_basis', []))
        if version == 7:
            history_order = archive['history_order']
            if (not isinstance(history_order, list)
                    or any(not isinstance(item, str) for item in history_order)):
                raise ValueError('history_order must be a list of version IDs')
            record_ids = [item['version_id'] for item in records + related_versions]
            basis_ids = [item['version_id'] for item in annotation_basis]
            if len(set(record_ids + basis_ids)) != len(record_ids) + len(basis_ids):
                raise ValueError('selected observations and annotation basis must have distinct version IDs')
            identities = {(item['scope'], item['message_id']) for item in records}
            if any((item['scope'], item['message_id']) not in identities
                   for item in related_versions):
                raise ValueError('related versions must belong to selected messages')
            by_id = {item['version_id']: item for item in records + related_versions}
            if (len(history_order) != len(set(history_order))
                    or set(history_order) != set(by_id)
                    or any((by_id[item]['scope'], by_id[item]['message_id']) not in identities
                           for item in history_order)):
                raise ValueError('history_order must list every selected-message revision exactly once')
            if any((item['scope'], item['message_id']) not in identities
                   for item in validate_annotations(archive.get('annotations', []))):
                raise ValueError('selected annotations must belong to selected observations')
            basis_by_id = {item['version_id']: item
                           for item in records + related_versions + annotation_basis}
            for annotation in archive.get('annotations', []):
                basis = basis_by_id.get(annotation['basis_version_id'])
                if (basis is None or (basis['scope'], basis['message_id']) !=
                        (annotation['scope'], annotation['message_id'])):
                    raise ValueError('annotation basis must be included and match its message')
        if version == 7:
            by_id = {item['version_id']: item for item in records + related_versions}
            records = [by_id[version_id] for version_id in archive['history_order']]
        else:
            records.extend(related_versions)
        records.extend(annotation_basis)
        annotations = validate_annotations(archive.get('annotations',[]))
        sessions = _validate_capture_sessions(archive.get('capture_sessions', []))
        evidence = _archive_capture_png(archive.get('capture_evidence', []))
        inserted = 0
        with self.connection:
            self.connection.execute('BEGIN IMMEDIATE')
            for record in records:
                previous = self.connection.execute('SELECT * FROM observations WHERE version_id=?',
                                                   (record['version_id'],)).fetchone()
                if previous:
                    existing = dict(previous)
                    detail = self.connection.execute(
                        'SELECT accessible_details FROM observation_details WHERE version_id=?',
                        (record['version_id'],)).fetchone()
                    if detail is not None:
                        existing[DETAIL_FIELD] = detail[0]
                    if any(existing[field] != record[field] for field in FIELDS):
                        raise ValueError('conflicting version_id: ' + record['version_id'])
                    if (DETAIL_FIELD in record
                            and existing.get(DETAIL_FIELD, EMPTY_DETAILS) != record[DETAIL_FIELD]):
                        raise ValueError('conflicting version_id: ' + record['version_id'])
                else:
                    self.connection.execute('INSERT INTO observations VALUES (?,?,?,?,?,?,?,?,?)',
                                            tuple(record[field] for field in FIELDS))
                    details = record.get(DETAIL_FIELD, EMPTY_DETAILS)
                    if details != EMPTY_DETAILS:
                        self.connection.execute('INSERT INTO observation_details VALUES (?,?)',
                                                (record['version_id'], details))
                    inserted += 1
            for record in annotations:
                previous = self.annotation(record['scope'],record['message_id'])
                if previous is not None:
                    if previous != record:
                        raise ValueError('conflicting annotation: ' + record['message_id'])
                else:
                    self._write_annotation(record)
            for item in evidence:
                existing = self.connection.execute(
                    'SELECT png,sha256,width,height FROM capture_evidence WHERE scope=?',
                    (item['scope'],)).fetchone()
                if existing is not None:
                    if (existing['sha256'] != item['sha256'] or existing['width'] != item['width']
                            or existing['height'] != item['height'] or bytes(existing['png']) != item['png']):
                        raise ValueError('conflicting source image for capture scope: ' + item['scope'])
                    continue
                self.connection.execute('INSERT INTO capture_evidence VALUES (?,?,?,?,?,?)',
                    (item['scope'], item['png'], item['sha256'], item['width'], item['height'],
                     item['captured_at']))
            for item in sessions:
                existing = self.connection.execute(
                    'SELECT * FROM capture_sessions WHERE session_id=?', (item['session_id'],)).fetchone()
                if existing is not None:
                    current = dict(existing)
                    current['complete'] = bool(current['complete'])
                    if current != item:
                        raise ValueError('conflicting capture session: ' + item['session_id'])
                    continue
                self.connection.execute('INSERT INTO capture_sessions VALUES (?,?,?,?,?,?,?,?,?,?)',
                    tuple(int(item[key]) if key == 'complete' else item[key]
                          for key in CAPTURE_SESSION_FIELDS))
        return inserted

    def backup(self, path):
        path = Path(path)
        if path.resolve() == self.path.resolve() or (path.exists() and os.path.samefile(path, self.path)):
            raise ValueError('backup destination must differ from journal')
        fd, temporary = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
        os.close(fd)
        try:
            destination = sqlite3.connect(temporary)
            try:
                self.connection.backup(destination)
            finally:
                destination.close()
            with open(temporary, 'r+b') as saved:
                os.fsync(saved.fileno())
            os.replace(temporary, path)
            if os.name == 'posix':
                directory_fd = os.open(path.parent, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
                try:
                    try:
                        os.fsync(directory_fd)
                    except OSError as error:
                        raise OSError(
                            f'backup was written, but its directory could not be synchronized: {error}'
                        ) from error
                finally:
                    os.close(directory_fd)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def close(self):
        self.connection.close()
