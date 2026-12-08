import os
from spellcursor.storage.journal import Journal


def test_live_head_survives_future_imports_clock_rollback_and_restart(tmp_path):
    from spellcursor.storage.journal import export_records

    path = tmp_path / 'journal.sqlite'
    journal = Journal(path)
    first = journal.observe('room', '1', 'A', observed_at='2026-09-20T12:00:00Z')
    future = dict(journal.observations()[0], version_id='future', text='future A',
                  observed_at='2099-01-01T00:00:00Z')
    archive = export_records([future], 'json')
    journal.import_json(archive)
    assert journal.latest('room', ['1'])[0]['version_id'] == first
    second = journal.observe('room', '1', 'B', observed_at='2020-01-01T00:00:00Z')
    assert journal.observe('room', '1', 'B', observed_at='2019-01-01T00:00:00Z') == second
    assert len(journal.observations()) == 3
    journal.close()
    journal = Journal(path)
    assert journal.latest('room', ['1'])[0]['version_id'] == second
    assert journal.observe('room', '1', 'B') == second
    journal.close()

    imported = Journal(tmp_path / 'import-only.sqlite')
    imported.import_json(archive)
    assert imported.latest('room', ['1'])[0]['version_id'] == 'future'
    current = imported.observe('room', '1', 'B')
    assert imported.observe('room', '1', 'B') == current
    assert imported.latest('room', ['1'])[0]['version_id'] == current
    assert len(imported.observations()) == 2
    imported.close()


def test_live_head_failure_rolls_back_observation(tmp_path):
    import sqlite3
    import pytest

    journal = Journal(tmp_path / 'journal.sqlite')
    first = journal.observe('room', '1', 'A')
    journal.connection.execute('''CREATE TRIGGER reject_head BEFORE UPDATE ON current_observations
        BEGIN SELECT RAISE(ABORT, 'head update failed'); END''')
    with pytest.raises(sqlite3.IntegrityError, match='head update failed'):
        journal.observe('room', '1', 'B')
    assert len(journal.observations()) == 1
    assert journal.latest('room', ['1'])[0]['version_id'] == first
    journal.close()


def test_latest_uses_chronology_after_import_and_keeps_equal_time_edits(tmp_path):
    import json
    import pytest
    from spellcursor.storage.journal import export_records

    journal = Journal(tmp_path / 'journal.sqlite')
    current = journal.observe('room', '1', 'B', observed_at='2026-09-20T12:00:00+00:00')
    older = dict(journal.observations()[0], version_id='older', text='A',
                 observed_at='2026-09-20T13:00:00+02:00')
    journal.import_json(export_records([older], 'json'))
    assert journal.latest('room', ['missing', '1', '1'])[0]['version_id'] == current
    assert journal.observe('room', '1', 'B') == current
    assert len(journal.observations()) == 2
    stamp = '2026-09-20T14:00:00+00:00'
    revisions = [journal.observe('room', '2', text, observed_at=stamp) for text in ('A', 'B', 'A')]
    assert len(set(revisions)) == 3
    assert journal.latest('room', ['2'])[0]['version_id'] == revisions[-1]
    assert journal.latest('elsewhere', ['1', '2']) == []
    before = journal.observations()
    for stamp in ('garbage', '2026-09-20T14:00:00'):
        invalid = dict(older, version_id='invalid', observed_at=stamp)
        with pytest.raises(ValueError, match='observed_at'):
            journal.import_json(json.dumps({'schema_version': 1, 'observations': [invalid]}))
        assert journal.observations() == before
    journal.close()


def test_disk_versions_and_scopes(tmp_path):
    path = tmp_path / 'journal.sqlite'
    journal = Journal(path)
    first = journal.observe('room', '1', 'A')
    assert journal.observe('room', '1', 'A') == first
    journal.observe('room', '1', 'B')
    journal.observe('room', '1', 'A')
    journal.observe('other', '1', 'A')
    journal.close()
    journal = Journal(path)
    assert [r['text'] for r in journal.observations('room', '1')] == ['A', 'B', 'A']
    assert len(journal.observations()) == 4
    journal.close()


def test_selection_backup_and_private_permissions(tmp_path):
    journal = Journal(tmp_path / 'original.sqlite')
    journal.observe('r', 'x', 'hello')
    journal.set_selected('r', ['x', 'y', 'x'])
    journal.set_selected('other', ['z'])
    backup = tmp_path / 'backup.sqlite'
    journal.backup(backup)
    if os.name == "posix":
        assert journal.path.stat().st_mode & 0o777 == 0o600
        assert backup.stat().st_mode & 0o777 == 0o600
    journal.close()
    for path in (journal.path, backup):
        restored = Journal(path)
        assert restored.selected('r') == ['x', 'y']
        assert restored.selected('other') == ['z']
        assert restored.observations()[0]['text'] == 'hello'
        restored.close()


def test_json_merge_validation_and_rollback(tmp_path):
    import json
    import pytest
    from spellcursor.storage.journal import export_records

    original = Journal(tmp_path / 'original.sqlite')
    original.observe('r', 'x', 'A')
    original.observe('r', 'x', 'B')
    records = original.observations()
    archive = export_records(records, 'json')
    target = Journal(tmp_path / 'target.sqlite')
    assert target.import_json(archive) == 2
    assert target.import_json(archive) == 0
    assert target.observations() == records
    new_record = dict(records[0], version_id='new')
    conflicting = dict(records[1], text='tampered')
    with pytest.raises(ValueError, match='conflicting'):
        target.import_json(export_records([new_record, conflicting], 'json'))
    assert target.observations() == records
    for invalid in (
        {'schema_version': True, 'observations': records},
        {'schema_version': 1, 'observations': [records[0], records[0]]},
        {'schema_version': 1, 'observations': [dict(records[0], text=42)]},
        {'schema_version': 1, 'observations': [dict(records[0], extra='bad')]},
    ):
        with pytest.raises(ValueError):
            target.import_json(json.dumps(invalid))
        assert target.observations() == records
    original.close()
    target.close()


def test_exports_preserve_order_unicode_and_escape(tmp_path):
    import csv
    import io
    import json
    from spellcursor.storage.journal import export_records

    journal = Journal(tmp_path / 'journal.sqlite')
    journal.observe('r', 'x', '<雪> & "hi"\nnext', author='=FORMULA()')
    journal.observe('r', 'y', '  +FORMULA()')
    records = journal.observations()[::-1]
    assert export_records(records, 'txt') == '  +FORMULA()\n<雪> & "hi"\nnext'
    assert export_records(records, 'html') == '<p>  +FORMULA()</p>\n<p>&lt;雪&gt; &amp; &quot;hi&quot;<br>next</p>'
    assert json.loads(export_records(records, 'json'))['observations'] == records
    rows = list(csv.DictReader(io.StringIO(export_records(records, 'csv'))))
    assert rows[0]['text'] == "'  +FORMULA()"
    assert rows[1]['text'] == records[1]['text']
    assert rows[1]['author'] == "'=FORMULA()"
    journal.close()


def test_backup_failure_keeps_destination_and_cleans_temporary(tmp_path, monkeypatch):
    import pytest
    import spellcursor.storage.journal as module

    journal = Journal(tmp_path / 'journal.sqlite')
    destination = tmp_path / 'existing.sqlite'
    destination.write_bytes(b'previous backup')

    def fail_replace(*args):
        raise OSError('replace failed')

    monkeypatch.setattr(module.os, 'replace', fail_replace)
    with pytest.raises(OSError, match='replace failed'):
        journal.backup(destination)
    assert destination.read_bytes() == b'previous backup'
    assert not list(tmp_path.glob('.existing.sqlite.*'))
    with pytest.raises(ValueError, match='differ'):
        journal.backup(journal.path)
    journal.close()


def test_selected_versions_survive_edits_and_restart(tmp_path):
    path = tmp_path / 'selected.sqlite'
    journal = Journal(path)
    journal.observe('room', 'one', 'Selected original')
    journal.set_selected('room', ['one'])
    journal.observe('room', 'one', 'Later edit')
    journal.close()
    journal = Journal(path)
    assert journal.selected_records('room')[0]['text'] == 'Selected original'
    journal.set_selected('room', [])
    journal.set_selected('room', ['one'])
    assert journal.selected_records('room')[0]['text'] == 'Later edit'
    journal.close()
