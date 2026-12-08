"""Reviewed selection/consent helpers for the synthetic floating demo.

This is not a standalone dashboard. The frozen portal overlay overrides text
execution with the native asynchronous SelectedTextAction.
"""
from pathlib import Path
from qtpy.QtCore import Qt
from qtpy.QtWidgets import (QWidget, QDialog, QVBoxLayout, QHBoxLayout,
    QScrollArea, QFrame, QLabel, QPlainTextEdit, QCheckBox, QDialogButtonBox)
from spellcursor.extensions.isolated_worker import Approval, SELECTION_READ_TEXT, run_extension

from spellcursor.ui.selected_text_action import BUNDLED_SOURCE
EXTENSION = BUNDLED_SOURCE


class OverlayExtensionHost(QWidget):
    def selection_changed(self):
        count = len(self.rows.selectedIndexes())
        self.selection_hint.setText(f"{count} line{'s' if count != 1 else ''} selected" if count else "No text selected")
        self.run_button.setEnabled(count > 0)
        self.result.clear()

    def approve(self, review):
        dialog = QDialog(self)
        dialog.setWindowTitle("Run this Python extension?")
        available=self.screen().availableGeometry()
        dialog.setMaximumSize(max(320,available.width()-32),max(280,available.height()-48))
        dialog.resize(min(650,dialog.maximumWidth()),min(720,dialog.maximumHeight()))
        dialog.setStyleSheet("""
            QDialog {background:#ffffff;color:#1f2937;}
            QLabel,QCheckBox {color:#1f2937;background:transparent;font-size:14px;}
            QPlainTextEdit {background:#f4f6f9;color:#172335;border:1px solid #c3ced9;border-radius:8px;padding:10px;font-family:'DejaVu Sans Mono';font-size:12px;}
            QPushButton {background:#eaf0f8;color:#183b60;border:1px solid #a7b8cc;border-radius:18px;padding:9px 20px;font-size:14px;}
            QPushButton:disabled {color:#788491;background:#e8ecf0;}
            QCheckBox {padding:7px 0;spacing:10px;}
            QCheckBox::indicator {width:18px;height:18px;border:1px solid #526b85;border-radius:3px;background:white;}
            QCheckBox::indicator:checked {background:#b9ddff;border:3px solid #315e89;}
        """)
        outer=QVBoxLayout(dialog);outer.setContentsMargins(0,0,0,12)
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QFrame.NoFrame)
        page=QWidget();page.setStyleSheet("background:white;");scroll.setWidget(page);outer.addWidget(scroll,1)
        layout = QVBoxLayout(page); layout.setContentsMargins(24,24,24,12);layout.setSpacing(12)
        heading=QLabel("Run this Python extension?");heading.setStyleSheet("font-size:23px;font-weight:600;");layout.addWidget(heading)
        warning=QLabel(review.warning);warning.setWordWrap(True);warning.setTextFormat(Qt.PlainText)
        warning.setStyleSheet("background:#fff3dc;color:#57390a;border:1px solid #e8c483;border-radius:10px;padding:14px;font-size:14px;")
        layout.addWidget(warning)
        data=QLabel("Data requested: " + ", ".join(review.requested_capabilities));data.setWordWrap(True);layout.addWidget(data)
        source_title=QLabel("Exact code for this run");source_title.setStyleSheet("font-weight:600;");layout.addWidget(source_title)
        source=QPlainTextEdit();source.setReadOnly(True);source.setAccessibleName("Exact Python source for review");source.setPlainText(review.source);source.setMinimumSize(0,160);source.setMaximumHeight(260);layout.addWidget(source,1)
        fingerprint=QLabel("SHA-256: " + review.source_sha256);fingerprint.setWordWrap(True);fingerprint.setTextInteractionFlags(Qt.TextSelectableByMouse);fingerprint.setStyleSheet("font-size:11px;color:#4b6074;");layout.addWidget(fingerprint)
        code=QCheckBox("Approve this unsandboxed run")
        selection=QCheckBox("Share only selected OCR text")
        layout.addWidget(code);layout.addWidget(selection)
        buttons=QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Run once")
        buttons.button(QDialogButtonBox.Ok).setEnabled(False)
        code.toggled.connect(buttons.button(QDialogButtonBox.Ok).setEnabled)
        buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);outer.addWidget(buttons,0,Qt.AlignRight)
        if dialog.exec() != QDialog.Accepted or not code.isChecked():return None
        return Approval(review.source_sha256, True, frozenset({SELECTION_READ_TEXT}) if selection.isChecked() else frozenset())

    def run_selected(self):
        # Freeze the exact reviewed row selection before the modal consent UI.
        selected = sorted(self.rows.selectedIndexes(), key=lambda index: index.row())
        if not selected:
            self.status.setText("Select at least one reviewed OCR row first.")
            return
        text = "\n".join(self.rows.item(index.row()).text() for index in selected)
        self.result.clear()
        try:
            result = run_extension(EXTENSION, approve=self.approve,
                requested_capabilities=(SELECTION_READ_TEXT,), selected_text_provider=lambda: text)
            self.result.setPlainText(result.text if result.status == "ok" else "")
            self.status.setText(f"Extension: {result.status}" + (f" ({result.error})" if result.error else ""))
        except (OSError, ValueError, RuntimeError) as error:
            self.status.setText(f"Extension failed: {type(error).__name__}")
