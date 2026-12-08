import json
import sqlite3
import pytest
from spellcursor.storage.journal import Journal


def test_notes_stay_with_message_and_basis_across_edits_restart_and_tags(tmp_path):
    path=tmp_path/'notes.sqlite'
    j=Journal(path)
    version=j.observe('room-a','1','Original')
    j.save_annotation('room-a','1',version,notes='Follow up',analysis='Possible misunderstanding',focus='Resolve one question',parked='Unsent context',tags=['Project',' project ','跨对话'])
    j.observe('room-a','1','Edited')
    other=j.observe('room-b','1','Other conversation')
    j.save_annotation('room-b','1',other,notes='A second note',tags=['project'])
    j.close();j=Journal(path)
    a=j.annotation('room-a','1')
    assert a['basis_version_id']==version and a['notes']=='Follow up'
    assert a['tags']==['Project','跨对话']
    assert len(j.annotations(tag='PROJECT'))==2
    assert [r['scope'] for r in j.annotations(query='misunderstanding')]==['room-a']
    assert j.versions([a['basis_version_id']])[0]['text']=='Original'
    j.close()


def test_workspace_archive_roundtrip_and_conflicting_import_are_atomic(tmp_path):
    j=Journal(tmp_path/'source.sqlite');v=j.observe('room','1','Message')
    j.save_annotation('room','1',v,notes='Keep',tags=['group'])
    data=j.export_archive();parsed=json.loads(data)
    assert parsed['schema_version']==3
    restored=Journal(tmp_path/'restored.sqlite');restored.import_json(data)
    assert restored.annotations()==j.annotations()
    assert restored.import_json(data)==0
    conflict=json.loads(data);conflict['annotations'][0]['notes']='Overwrite'
    new=dict(parsed['observations'][0],version_id='new-version',text='Uncommitted import')
    conflict['observations'].append(new)
    with pytest.raises(ValueError,match='conflicting annotation'):
        restored.import_json(json.dumps(conflict))
    assert len(restored.observations())==1 and restored.annotation('room','1')['notes']=='Keep'
    backup=tmp_path/'backup.sqlite';j.backup(backup)
    copy=Journal(backup);assert copy.annotations()==j.annotations()
    copy.close();restored.close();j.close()


def test_note_save_failure_preserves_previous_and_rejects_wrong_basis(tmp_path):
    j=Journal(tmp_path/'notes.sqlite');v=j.observe('room','1','Message')
    j.save_annotation('room','1',v,notes='Saved',tags=['old'])
    with pytest.raises(ValueError,match='basis'):
        j.save_annotation('elsewhere','1',v,notes='Wrong scope')
    j.connection.execute("CREATE TRIGGER reject_tag BEFORE INSERT ON message_tags BEGIN SELECT RAISE(ABORT,'no space'); END")
    with pytest.raises(sqlite3.IntegrityError):
        j.save_annotation('room','1',v,notes='Lost update',tags=['new'])
    assert j.annotation('room','1')['notes']=='Saved'
    assert j.annotation('room','1')['tags']==['old']
    j.close()
