"""Local, append-only observations. Source identities are opaque, never inferred."""

import csv
from datetime import datetime, timezone
import html
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import uuid

FIELDS = ('version_id', 'scope', 'message_id', 'text', 'author', 'source_time',
          'source', 'identity', 'observed_at')


def _validate_records(records):
    if not isinstance(records, list):
        raise ValueError('observations must be a list')
    seen = set()
    for record in records:
        if not isinstance(record, dict) or set(record) != set(FIELDS):
            raise ValueError('invalid observation fields')
        if any(not isinstance(record[field], str) for field in FIELDS):
            raise ValueError('observation fields must be strings')
        if not record['version_id'] or record['version_id'] in seen:
            raise ValueError('empty or duplicate version_id')
        seen.add(record['version_id'])
    return records


def export_records(records, format):
    """Export precisely the supplied records, in their supplied order."""
    records = _validate_records(list(records))
    format = format.lower()
    if format == 'json':
        return json.dumps({'schema_version': 1, 'observations': records},
                          ensure_ascii=False, indent=2)
    if format == 'txt':
        return '\n'.join(record['text'] for record in records)
    if format == 'html':
        return '\n'.join('<p>' + html.escape(record['text']).replace('\n', '<br>') + '</p>'
                         for record in records)
    if format == 'csv':
        output = io.StringIO(newline='')
        writer = csv.writer(output)
        writer.writerow(FIELDS)
        for record in records:
            # Spreadsheet applications can execute cells even after whitespace.
            writer.writerow("'" + value if value.lstrip().startswith(('=', '+', '-', '@'))
                            or value.startswith(('\t', '\r', '\n')) else value
                            for value in (record[field] for field in FIELDS))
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
        with self.connection:
            self.connection.execute('''CREATE TABLE IF NOT EXISTS observations (
                version_id TEXT PRIMARY KEY, scope TEXT NOT NULL, message_id TEXT NOT NULL,
                text TEXT NOT NULL, author TEXT NOT NULL, source_time TEXT NOT NULL,
                source TEXT NOT NULL, identity TEXT NOT NULL, observed_at TEXT NOT NULL)''')
            self.connection.execute('CREATE INDEX IF NOT EXISTS observation_identity ON observations(scope, message_id)')
            self.connection.execute('''CREATE TABLE IF NOT EXISTS selections (
                scope TEXT NOT NULL, message_id TEXT NOT NULL, position INTEGER NOT NULL,
                PRIMARY KEY(scope, message_id))''')

    def observe(self, scope, message_id, text, author='', source_time='',
                source='accessibility', identity='exact', observed_at=None):
        record = dict(zip(FIELDS, (str(uuid.uuid4()), scope, message_id, text, author,
                                  source_time, source, identity,
                                  datetime.now(timezone.utc).isoformat() if observed_at is None else observed_at)))
        _validate_records([record])
        with self.connection:
            self.connection.execute('BEGIN IMMEDIATE')
            previous = self.connection.execute(
                'SELECT * FROM observations WHERE scope=? AND message_id=? ORDER BY rowid DESC LIMIT 1',
                (scope, message_id)).fetchone()
            if previous and all(previous[field] == record[field] for field in FIELDS[1:-1]):
                return previous['version_id']
            self.connection.execute('INSERT INTO observations VALUES (?,?,?,?,?,?,?,?,?)',
                                    tuple(record[field] for field in FIELDS))
        return record['version_id']

    def observations(self, scope=None, message_id=None):
        filters, values = [], []
        for field, value in (('scope', scope), ('message_id', message_id)):
            if value is not None:
                filters.append(field + '=?')
                values.append(value)
        query = 'SELECT * FROM observations'
        if filters:
            query += ' WHERE ' + ' AND '.join(filters)
        return [dict(row) for row in self.connection.execute(query + ' ORDER BY rowid', values)]

    def set_selected(self, scope, ids):
        ids = list(ids)
        if not isinstance(scope, str) or any(not isinstance(value, str) for value in ids):
            raise ValueError('selection scope and IDs must be strings')
        with self.connection:
            self.connection.execute('DELETE FROM selections WHERE scope=?', (scope,))
            self.connection.executemany('INSERT INTO selections VALUES (?,?,?)',
                                        ((scope, value, index) for index, value in enumerate(dict.fromkeys(ids))))

    def selected(self, scope):
        return [row[0] for row in self.connection.execute(
            'SELECT message_id FROM selections WHERE scope=? ORDER BY position', (scope,))]

    def import_json(self, data):
        archive = json.loads(data)
        if (not isinstance(archive, dict) or set(archive) != {'schema_version', 'observations'}
                or type(archive['schema_version']) is not int or archive['schema_version'] != 1):
            raise ValueError('unsupported journal archive schema')
        records = _validate_records(archive['observations'])
        inserted = 0
        with self.connection:
            self.connection.execute('BEGIN IMMEDIATE')
            for record in records:
                previous = self.connection.execute('SELECT * FROM observations WHERE version_id=?',
                                                   (record['version_id'],)).fetchone()
                if previous:
                    if dict(previous) != record:
                        raise ValueError('conflicting version_id: ' + record['version_id'])
                else:
                    self.connection.execute('INSERT INTO observations VALUES (?,?,?,?,?,?,?,?,?)',
                                            tuple(record[field] for field in FIELDS))
                    inserted += 1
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
            with open(temporary, 'rb') as saved:
                os.fsync(saved.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def close(self):
        self.connection.close()
