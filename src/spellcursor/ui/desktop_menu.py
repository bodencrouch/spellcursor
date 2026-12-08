# Copyright (C) 2026 Boden Crouch
# SPDX-License-Identifier: AGPL-3.0-only

"""Native menus assembled from extension contributions and shared app controls."""
import json

from qtpy.QtCore import QSettings
from qtpy.QtWidgets import QActionGroup
from qtpy.QtWidgets import QMenu, QMessageBox

from spellcursor.extensions.catalog import action_command

_SELECTION_COMMANDS = {'spellcursor.copy_selected', 'spellcursor.export_selected', 'spellcursor.message.notes'}
_EXPORT_FORMATS = (
    ('txt', 'Plain Text…'), ('html', 'HTML…'), ('csv', 'CSV…'), ('json', 'JSON…'),
    ('json-notes', 'JSON with Private Notes…'),
    ('json-notes-crop', 'JSON with Notes and Source Images…'),
)


def migrate_action_preferences(actions):
    """Keep settings for former host menu entries on their extension commands."""
    settings = QSettings()
    actions = tuple(actions)
    aliases = {}
    for action in actions:
        aliases.setdefault(action_command(action), action.id)
    for key in ('actionOrder', 'hiddenActions'):
        original = settings.value(key, [], type=list)
        migrated = list(dict.fromkeys(aliases.get(ident, ident) for ident in original))
        if migrated != original:
            settings.setValue(key, migrated)
    try:
        original = json.loads(settings.value('actionShortcuts', '{}'))
    except (TypeError, ValueError):
        return
    if not isinstance(original, dict):
        return
    migrated = dict(original)
    for ident, shortcut in original.items():
        alias = aliases.get(ident, ident)
        if alias != ident:
            migrated.setdefault(alias, shortcut)
            migrated.pop(ident, None)
    if migrated != original:
        settings.setValue('actionShortcuts', json.dumps(migrated, sort_keys=True))


def _add_contribution(menu, owner, action):
    command = action_command(action)
    title = action.title.replace('&', '&&')
    if command == 'spellcursor.export_selected':
        exports = menu.addMenu(title)
        item = exports.menuAction()
        for format, label in _EXPORT_FORMATS:
            entry = exports.addAction(label, lambda _checked=False, f=format: owner.save_selection(f))
            if format.startswith('json-notes'):
                entry.setToolTip('Includes private notes.' if format == 'json-notes' else
                                 'Includes private notes and saved source images, which may show nearby content.')
    else:
        shortcut = owner._shortcut_bindings.get(action.id)
        item = menu.addAction(title + ('\t' + shortcut if shortcut else ''))
        if command == 'spellcursor.selection.mode':
            item.setCheckable(True)
            item.triggered.connect(lambda checked: owner.begin_selection() if checked else owner.end_selection())
        else:
            item.triggered.connect(lambda _checked=False: owner._run_extension_action(action))
        if command == 'spellcursor.capture.toggle':
            item.setCheckable(True)
    item.setData(action.id)
    item.setToolTip(action.description + '\n\n' + action.compatibility_detail)

    def refresh():
        if any(part in _SELECTION_COMMANDS for part in action.workflow):
            item.setEnabled(bool(owner.selected_ids))
        if command == 'spellcursor.pass_through':
            item.setEnabled(owner.selecting)
        if command == 'spellcursor.selection.mode':
            item.setChecked(owner.selecting)
        if command == 'spellcursor.capture.toggle':
            item.setChecked(owner.running)
    menu.aboutToShow.connect(refresh)
    refresh()


def build_menu(owner):
    menu = QMenu(owner)
    settings = QSettings()
    order = settings.value('actionOrder', [], type=list)
    hidden = set(settings.value('hiddenActions', [], type=list))
    ids = list(dict.fromkeys([*order, *owner._action_specs]))
    for package in sorted(owner.extension_catalog.packages, key=lambda item: not bool(item.supported_apps)):
        actions = [owner._action_specs[ident] for ident in ids
                   if ident not in hidden and ident in owner._action_specs
                   and getattr(owner._action_specs[ident], 'extension_id', None) == package.id]
        if not actions:
            continue
        extension_menu = menu.addMenu(package.name.replace('&', '&&'))
        # Keep each declared section together; custom ordering applies within it.
        sections = dict.fromkeys(action.section for action in actions)
        for index, section in enumerate(sections):
            if index:
                extension_menu.addSeparator()
            for action in actions:
                if action.section == section:
                    _add_contribution(extension_menu, owner, action)
    if menu.actions():
        menu.addSeparator()
    preferences = menu.addMenu('Settings')
    sources = preferences.addMenu('Message Source')
    group = QActionGroup(sources)
    group.setExclusive(True)
    choices = [(None, 'None'), *((key, provider.display_name) for key, provider in
                                sorted(owner.message_providers.items()))]
    source_items = []
    def refresh_source():
        current = owner.provider.key if owner.provider is not None else None
        for key, item in source_items:
            item.setChecked(key == current)
    def choose_source(checked, key):
        if checked:
            owner.set_message_provider(key)
            refresh_source()
    for key, name in choices:
        item = sources.addAction(name.replace('&', '&&'))
        item.setData(key)
        item.setCheckable(True)
        group.addAction(item)
        item.triggered.connect(lambda checked, selected=key: choose_source(checked, selected))
        source_items.append((key, item))
    sources.aboutToShow.connect(refresh_source)
    refresh_source()
    preferences.addSeparator()
    preferences.addAction('Actions and Shortcuts…', owner.action_preferences)
    if 'spellcursor.reduce_motion.toggle' not in hidden:
        motion = preferences.addAction('Reduce Motion')
        motion.setCheckable(True)
        motion.setData('spellcursor.reduce_motion.toggle')
        motion.triggered.connect(lambda checked: setattr(owner, 'reduced_motion', checked))
        preferences.aboutToShow.connect(lambda: motion.setChecked(owner.reduced_motion))
        motion.setChecked(owner.reduced_motion)
    menu.addAction('About Spellcursor…', lambda: QMessageBox.about(owner, 'About Spellcursor',
        '<b>Spellcursor 0.1.0</b>'
        '<p>Copyright (C) 2026 Boden Crouch</p>'
        '<p>Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-only). '
        'See LICENSE, NOTICE, TERMS.md, and PRIVACY.md at '
        '<a href="https://github.com/bodencrouch/spellcursor">github.com/bodencrouch/spellcursor</a>.</p>'
        '<p>PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND.</p>'
        '<p>Spellcursor is an independent local desktop utility not affiliated with or endorsed by any '
        'third-party application or service. Optional third-party extensions are independent works outside '
        "Spellcursor's control.</p>"))
    menu.addSeparator()
    menu.addAction('Quit Spellcursor', owner.close).setData('spellcursor.quit')
    return menu
