"""Readable opaque graphite surfaces; no compositor blur dependency."""
STYLE = """
QWidget { background: #171D26; color: #EDF5FA; }
QPushButton, QToolButton { background: #232D3A; border: 1px solid #536477;
 border-radius: 8px; min-height: 36px; padding: 0 10px; }
QSpinBox, QComboBox { min-height: 36px; padding: 0 8px; }
QCheckBox::indicator { width: 18px; height: 18px; }
QPushButton:hover, QToolButton:hover { border-color: #6ED8ED; }
QPushButton:focus, QToolButton:focus, QComboBox:focus, QSpinBox:focus, QTextEdit:focus, QListWidget:focus { border: 2px solid #6ED8ED; }
QPushButton:disabled { color: #8898A9; }
QMenu::item:disabled { color: #8898A9; }
QPushButton[primary="true"] { background: #6ED8ED; color: #171D26; font-weight: 600; }
QListWidget, QTextEdit { background: #232D3A; border: 1px solid #536477; border-radius: 8px; padding: 6px; }
QListWidget::item { min-height: 32px; }
QListWidget::item:selected { background: #365565; color: #FFFFFF; }
QLabel[title="true"] { font-weight: 600; }
QLabel[secondary="true"] { color: #BCCCD8; }
QLabel[moveHandle="true"] { background: #232D3A; border: 1px solid #536477; border-radius: 6px; padding: 0 10px; }
QTabBar::tab { min-height: 36px; padding: 0 16px; }
QToolTip { color: #EDF5FA; background: #232D3A; border: 1px solid #6ED8ED; }
"""


def apply_theme(application):
    from qtpy.QtGui import QColor, QPalette
    application.setStyle("Fusion")
    palette = QPalette()
    for role, color in ((QPalette.Window, "#171D26"), (QPalette.WindowText, "#EDF5FA"),
                        (QPalette.Base, "#232D3A"), (QPalette.AlternateBase, "#171D26"),
                        (QPalette.Text, "#EDF5FA"), (QPalette.Button, "#232D3A"),
                        (QPalette.ButtonText, "#EDF5FA"), (QPalette.Highlight, "#365565"),
                        (QPalette.HighlightedText, "#FFFFFF"), (QPalette.Light, "#8898A9"),
                        (QPalette.Mid, "#8898A9"), (QPalette.Dark, "#536477")):
        palette.setColor(role, QColor(color))
    application.setPalette(palette)
    application.setStyleSheet(STYLE)
