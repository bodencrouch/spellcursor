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

ANNOTATION_FIELDS = ('scope', 'message_id', 'basis_version_id', 'notes', 'analysis', 'focus', 'parked', 'updated_at')

FIELDS = ('version_id', 'scope', 'message_id', 'text', 'author', 'source_time',
          'source', 'identity', 'observed_at')


def _observation_time(value):
    try:
        result = datetime.fromisoformat(value)
        if result.tzinfo is None or result.utcoffset() is None:
            raise ValueError('timezone required')
        return result.astimezone(timezone.utc)
    except (ValueError, OverflowError) as error:
        raise ValueError('observed_at must be a valid timestamp with a timezone') from error


def _validate_records(records):
    if not isinstance(records, list):
        raise ValueError('observations must be a list')
    seen = set()
    for record in records:
        if not isinstance(record, dict) or set(record) != set(FIELDS):
            raise ValueError('invalid observation fields')
        if any(not isinstance(record[field], str) for field in FIELDS):
            raise ValueError('observation fields must be strings')
        _observation_time(record['observed_at'])
        if not record['version_id'] or record['version_id'] in seen:
            raise ValueError('empty or duplicate version_id')
        seen.add(record['version_id'])
    return records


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
        self.connection.create_function('casefold', 1, str.casefold, deterministic=True)
        with self.connection:
            self.connection.execute('''CREATE TABLE IF NOT EXISTS observations (
                version_id TEXT PRIMARY KEY, scope TEXT NOT NULL, message_id TEXT NOT NULL,
                text TEXT NOT NULL, author TEXT NOT NULL, source_time TEXT NOT NULL,
                source TEXT NOT NULL, identity TEXT NOT NULL, observed_at TEXT NOT NULL)''')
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

    def observe(self, scope, message_id, text, author='', source_time='',
                source='accessibility', identity='exact', observed_at=None):
        record = dict(zip(FIELDS, (str(uuid.uuid4()), scope, message_id, text, author,
                                  source_time, source, identity,
                                  datetime.now(timezone.utc).isoformat() if observed_at is None else observed_at)))
        _validate_records([record])
        with self.connection:
            self.connection.execute('BEGIN IMMEDIATE')
            latest = self.latest(scope, [message_id])
            previous = latest[0] if latest else None
            if previous and all(previous[field] == record[field] for field in FIELDS[1:-1]):
                record = previous
            else:
                self.connection.execute('INSERT INTO observations VALUES (?,?,?,?,?,?,?,?,?)',
                                        tuple(record[field] for field in FIELDS))
            self.connection.execute('''INSERT INTO current_observations VALUES (?,?,?)
                ON CONFLICT(scope, message_id) DO UPDATE SET version_id=excluded.version_id''',
                (scope, message_id, record['version_id']))
        return record['version_id']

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
                result.append({field: latest[field] for field in FIELDS})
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
            filters.append(f'instr(casefold({fields}), ?) > 0')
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
        return [dict(row) for row in self.connection.execute(statement, values)]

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
        return records

    def selected_records(self, scope):
        return [dict(row) for row in self.connection.execute('''SELECT observations.* FROM selections
            JOIN selection_versions USING(scope, message_id)
            JOIN observations ON observations.version_id=selection_versions.version_id
            WHERE selections.scope=? ORDER BY selections.position''', (scope,))]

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
        return json.dumps({'schema_version':2,'observations':self.observations(),
                           'annotations':self.annotations()}, ensure_ascii=False,indent=2)

    def import_json(self, data):
        archive = json.loads(data)
        if not isinstance(archive, dict) or type(archive.get('schema_version')) is not int:
            raise ValueError('unsupported journal archive schema')
        version = archive['schema_version']
        expected = {'schema_version','observations'} | ({'annotations'} if version == 2 else set())
        if version not in (1,2) or set(archive) != expected:
            raise ValueError('unsupported journal archive schema')
        records = _validate_records(archive['observations'])
        annotations = validate_annotations(archive.get('annotations',[]))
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
            for record in annotations:
                previous = self.annotation(record['scope'],record['message_id'])
                if previous is not None:
                    if previous != record:
                        raise ValueError('conflicting annotation: ' + record['message_id'])
                else:
                    self._write_annotation(record)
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
