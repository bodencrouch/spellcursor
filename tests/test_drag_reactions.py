import json
from dataclasses import replace

import pytest

from spellcursor.extensions.catalog import discover_extensions
from spellcursor.extensions.drag_reactions import matching_reactions, validated_target

TARGET = dict(role='Push Button', name='Example', description='', bounds=[10, 20, 80, 40])


def catalog(tmp_path, **fields):
    directory = tmp_path / 'extensions' / 'example.controls'
    directory.mkdir(parents=True, exist_ok=True)
    action = dict(id='example.controls.note', title='Notes', description='Open local notes',
                  workflow=['spellcursor.notes.tags'])
    action.update(fields)
    manifest = dict(manifest_version=1, id=directory.name, name='Control helpers',
                    version='1.0.0', api_version='1.0', supported_apps=[],
                    platforms={'linux': 'compatible'}, actions=[action])
    (directory / 'manifest.json').write_text(json.dumps(manifest))
    return discover_extensions(tmp_path, app_id='example-chat', platform='linux')


def test_legacy_manifest_has_no_reaction(tmp_path):
    found = catalog(tmp_path)
    assert not found.diagnostics
    assert not matching_reactions(found, TARGET)


def test_role_match_does_not_use_catalog_app_identity(tmp_path):
    found = catalog(tmp_path, target_roles=[' PUSH BUTTON '], reaction_label='Release to open notes')
    assert not found.diagnostics
    matches = matching_reactions(found, TARGET)
    assert len(matches) == 1
    assert matches[0].reaction_label == 'Release to open notes'
    assert not matching_reactions(found, dict(TARGET, role='link'))
    assert not matching_reactions(found, TARGET, hidden=[matches[0].id])
    app_scoped = replace(found.packages[0], supported_apps=('example-chat',))
    assert not matching_reactions(replace(found, packages=(app_scoped,)), TARGET)
    disabled = replace(found.packages[0], platforms=(('linux', 'incompatible'),))
    assert not matching_reactions(replace(found, packages=(disabled,)), TARGET)


@pytest.mark.parametrize('fields', [
    {'target_roles': ['button']}, {'reaction_label': 'Ready'},
    {'target_roles': [], 'reaction_label': 'Ready'},
    {'target_roles': ['button', 'BUTTON'], 'reaction_label': 'Ready'},
    {'target_roles': [1], 'reaction_label': 'Ready'},
    {'target_roles': ['button'], 'reaction_label': None},
    {'target_roles': ['button'], 'reaction_label': ''},
    {'target_roles': ['button'], 'reaction_label': 'x' * 73},
    {'target_roles': ['button'], 'reaction_label': 'bad\nlabel'},
])
def test_invalid_metadata_disables_only_package(tmp_path, fields):
    found = catalog(tmp_path, **fields)
    assert not found.packages
    assert len(found.diagnostics) == 1


@pytest.mark.parametrize('target', [None, [], {}, dict(TARGET, role=5),
    dict(TARGET, bounds=[0, 0, -1, 2]), dict(TARGET, bounds=[0, 0, 2]),
    dict(TARGET, bounds=[0, 0, float('nan'), 1]),
    dict(TARGET, bounds=[0, 0, float('inf'), 1]),
    dict(TARGET, bounds=[True, 0, 1, 1]), dict(TARGET, bounds=[10**1000, 0, 1, 1]), dict(TARGET, name='x' * 4097)])
def test_malformed_probe_fails_closed(tmp_path, target):
    found = catalog(tmp_path, target_roles=['push button'], reaction_label='Release for notes')
    assert validated_target(target) is None
    assert matching_reactions(found, target) == ()


def test_probe_copy_does_not_accept_unverified_app_id():
    target = dict(TARGET, app_id='example-chat')
    result = validated_target(target)
    assert result == TARGET
    result['bounds'][0] = 9
    assert target['bounds'][0] == 10


def test_multiple_reactions_have_stable_order(tmp_path):
    found = catalog(tmp_path, target_roles=['push button'], reaction_label='First')
    first = found.packages[0].actions[0]
    second = replace(first, id='example.controls.another', reaction_label='Second')
    package = replace(found.packages[0], actions=(first, second))
    found = replace(found, packages=(package,))
    assert matching_reactions(found, TARGET) == (second, first)
    assert matching_reactions(found, TARGET, order=[first.id]) == (first, second)


def test_request_point_is_preserved_and_validated():
    assert validated_target(dict(TARGET, point=[10, 20]))['point'] == (10, 20)
    for point in ([True, 1], [1], 'bad', [float('nan'), 1]):
        assert validated_target(dict(TARGET, point=point)) is None
