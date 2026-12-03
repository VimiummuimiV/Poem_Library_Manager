"""Update dialog: the release notes (commit messages) of the available update and the choice to install it."""
from html import escape

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QTextBrowser, QVBoxLayout

from core.web.updater import UpdateInfo, changes_url, installed_commit, short_commit

_DIALOG_SIZE = (560, 420)


def _notes_html(info: UpdateInfo) -> str:
    """Commit messages as paragraphs: the first line in bold, the rest below it."""
    if not info.messages:
        return "<p>Список изменений недоступен: приложение будет скачано целиком.</p>"
    paragraphs = []
    for message in info.messages:
        subject, _, body = message.partition("\n")
        paragraph = f"<p><b>{escape(subject)}</b>"
        if body.strip():
            paragraph += "<br>" + escape(body.strip()).replace("\n", "<br>")
        paragraphs.append(paragraph + "</p>")
    if info.outside_paths:
        files = ", ".join(info.outside_paths)
        paragraphs.append(f"<p>Изменились и файлы вне папки приложения ({escape(files)}): запустите скрипт установки заново.</p>")
    return "".join(paragraphs)


class UpdateDialog(QDialog):
    """Shows what an update changes; accepted when the user chooses to install it."""

    def __init__(self, info: UpdateInfo, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Доступно обновление")
        self.resize(*_DIALOG_SIZE)
        notes = QTextBrowser()
        notes.setHtml(_notes_html(info))
        github_button = QPushButton("GitHub")
        github_button.setAutoDefault(False)
        github_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(changes_url(info))))
        later_button = QPushButton("Позже")
        later_button.clicked.connect(self.reject)
        install_button = QPushButton("Обновить")
        install_button.setDefault(True)
        install_button.clicked.connect(self.accept)

        button_layout = QHBoxLayout()
        button_layout.addWidget(github_button)
        button_layout.addStretch(1)
        button_layout.addWidget(later_button)
        button_layout.addWidget(install_button)
        main_layout = QVBoxLayout(self)
        main_layout.addWidget(QLabel(f"Изменения: {short_commit(installed_commit() or '')} → {short_commit(info.latest_commit)}"))
        main_layout.addWidget(notes, 1)
        main_layout.addLayout(button_layout)
