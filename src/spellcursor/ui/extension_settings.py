"""Accessible preferences for ordering, hiding, and remapping Spellcursor actions."""

from spellcursor.extensions.catalog import action_command

from qtpy.QtCore import Qt
from qtpy.QtGui import QKeySequence
from qtpy.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QKeySequenceEdit,
)


class ActionSettingsDialog(QDialog):
    """Edit action presentation and Spellcursor-local shortcuts without running code."""

    RESERVED_SHORTCUTS = {
        "Ctrl+A": None,
        "Ctrl+N": "spellcursor.message.notes",
        "Ctrl+C": "spellcursor.copy_selected",
        "Escape": None,
        "Ctrl+Left": None,
        "Ctrl+Right": None,
        "Ctrl+Up": None,
        "Ctrl+Down": None,
        "Home": None,
        "End": None,
        "Space": None,
    }

    def __init__(self, actions, order=(), hidden=(), shortcuts=None, diagnostics=(),
                 shortcut_conflicts=(), parent=None):
        super().__init__(parent)
        self.setWindowTitle("Spellcursor · Actions and shortcuts")
        self.setMinimumWidth(440)
        self._actions = tuple(actions)
        self._diagnostics = tuple(diagnostics)
        self._shortcuts = dict(shortcuts or {})
        self._result = None

        root = QVBoxLayout(self)
        root.addWidget(QLabel(
            "Choose commands for each extension menu. Shortcuts work while Spellcursor has focus."
        ))
        self.items = QListWidget()
        self.items.setAccessibleName("Visible actions and order")
        self.items.setToolTip("Move actions up or down. Uncheck an action to hide it from the menu.")
        by_id = {action.id: action for action in self._actions}
        ranked = [ident for ident in order if ident in by_id]
        ranked.extend(action.id for action in self._actions if action.id not in ranked)
        hidden = set(hidden)
        for ident in ranked:
            action = by_id[ident]
            item = QListWidgetItem(action.title)
            detail = getattr(action, "compatibility_detail", action.description)
            item.setToolTip(f"{action.description}\n\n{detail}")
            item.setData(Qt.UserRole, ident)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            item.setCheckState(Qt.Unchecked if ident in hidden else Qt.Checked)
            self.items.addItem(item)
        root.addWidget(self.items, 1)

        move = QHBoxLayout()
        self.up = QPushButton("Move up")
        self.down = QPushButton("Move down")
        self.up.clicked.connect(lambda: self._move(-1))
        self.down.clicked.connect(lambda: self._move(1))
        move.addWidget(self.up)
        move.addWidget(self.down)
        move.addStretch(1)
        root.addLayout(move)

        root.addWidget(QLabel("Shortcut"))
        self.action_picker = QComboBox()
        self.action_picker.setAccessibleName("Action to assign a shortcut")
        for action in self._actions:
            title = action.title
            self.action_picker.addItem(title, action.id)
            index = self.action_picker.count() - 1
            detail = getattr(action, "compatibility_detail", action.description)
            self.action_picker.setItemData(index, detail, Qt.ToolTipRole)
        root.addWidget(self.action_picker)
        shortcut_row = QHBoxLayout()
        self.shortcut = QKeySequenceEdit()
        self.shortcut.setAccessibleName("Spellcursor-local shortcut")
        self.shortcut.setToolTip("Press a key combination. Clear it to remove the shortcut.")
        self.clear_shortcut = QPushButton("Clear")
        self.clear_shortcut.clicked.connect(lambda: self.shortcut.clear())
        shortcut_row.addWidget(self.shortcut, 1)
        shortcut_row.addWidget(self.clear_shortcut)
        root.addLayout(shortcut_row)
        self.conflict = QLabel()
        self.conflict.setWordWrap(True)
        root.addWidget(self.conflict)
        if self._diagnostics:
            summary = QLabel("Some extension packages are disabled:\n" + "\n".join(
                f"• {entry.directory.name}: {entry.message}" for entry in self._diagnostics[:5]
            ))
            summary.setWordWrap(True)
            summary.setAccessibleName("Extension package diagnostics")
            root.addWidget(summary)
        if shortcut_conflicts:
            summary = QLabel("Some shortcuts are disabled until conflicts are resolved:\n" +
                            "\n".join(shortcut_conflicts[:5]))
            summary.setWordWrap(True)
            root.addWidget(summary)
        self._active_shortcut_id = self.action_picker.currentData()
        self.action_picker.currentIndexChanged.connect(self._change_action)
        self.shortcut.keySequenceChanged.connect(self._check_conflict)
        self._load_shortcut()

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _move(self, delta):
        row = self.items.currentRow()
        target = row + delta
        if row < 0 or not 0 <= target < self.items.count():
            return
        item = self.items.takeItem(row)
        self.items.insertItem(target, item)
        self.items.setCurrentRow(target)

    def _load_shortcut(self, *_):
        ident = self.action_picker.currentData()
        self.shortcut.setKeySequence(QKeySequence(self._shortcuts.get(ident, "")))
        self._check_conflict(self.shortcut.keySequence())

    def _change_action(self, *_):
        previous = self._active_shortcut_id
        if previous:
            sequence = self.shortcut.keySequence().toString(QKeySequence.PortableText)
            if sequence:
                self._shortcuts[previous] = sequence
            else:
                self._shortcuts.pop(previous, None)
        self._active_shortcut_id = self.action_picker.currentData()
        self._load_shortcut()

    def _check_conflict(self, sequence):
        text = sequence.toString(QKeySequence.PortableText)
        current = self.action_picker.currentData()
        collision = next((action.title for action in self._actions
                          if action.id != current and self._shortcuts.get(action.id)
                          == text and text), None)
        reserved_for = self.RESERVED_SHORTCUTS.get(text, "missing") if text else "missing"
        current_action = next((action for action in self._actions if action.id == current), None)
        command = action_command(current_action) if current_action is not None else current
        reserved = (reserved_for != "missing" and reserved_for != command)
        if collision:
            message = f"Already assigned to {collision}. Choose a different shortcut."
        elif reserved:
            message = "This combination is reserved for Spellcursor selection or navigation."
        else:
            message = ""
        self.conflict.setText(message)

    def _accept(self):
        self._check_conflict(self.shortcut.keySequence())
        if self.conflict.text():
            return
        current = self.action_picker.currentData()
        if current:
            sequence = self.shortcut.keySequence().toString(QKeySequence.PortableText)
            if sequence:
                self._shortcuts[current] = sequence
            else:
                self._shortcuts.pop(current, None)
        owners = {}
        for ident, sequence in self._shortcuts.items():
            if sequence:
                owners.setdefault(sequence, []).append(ident)
        duplicate = next((sequence for sequence, ids in owners.items() if len(ids) > 1), None)
        if duplicate:
            self.conflict.setText(f"Resolve the duplicate {duplicate} shortcut before saving.")
            return
        order = [self.items.item(row).data(Qt.UserRole) for row in range(self.items.count())]
        hidden = [self.items.item(row).data(Qt.UserRole) for row in range(self.items.count())
                  if self.items.item(row).checkState() != Qt.Checked]
        self._result = {"order": order, "hidden": hidden, "shortcuts": self._shortcuts}
        self.accept()

    def values(self):
        return self._result
