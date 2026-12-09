"""Where to export the unique poems; the choice is remembered."""

from pathlib import Path

from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
)

from components.elided_label import ElidedLabel
from components.icon_button import IconButton
from core.state.ui_state import get_exports_dir, ui_state

_SOURCE_FOLDER_NAME = "Экспорт DOCX"
_MINIMUM_WIDTH = 560


class ExportDialog(QDialog):
    """Next to the TXT files, in the program data folder, or in any other folder."""

    def __init__(self, source_root: Path | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Экспорт в DOCX")
        self.setMinimumWidth(_MINIMUM_WIDTH)
        stored = ui_state.get("export") or {}
        custom = stored.get("folder")
        self._custom_folder = Path(custom) if custom else None
        self._folders = {
            "source": source_root / _SOURCE_FOLDER_NAME if source_root else None,
            "program": get_exports_dir(),
            "custom": self._custom_folder,
        }
        self._buttons = {
            "source": QRadioButton(f"Рядом с исходными файлами, в папке «{_SOURCE_FOLDER_NAME}»"),
            "program": QRadioButton("В папке программы (Документы / Poem_Library_Manager_Data / exports)"),
            "custom": QRadioButton("В другой папке"),
        }
        group = QButtonGroup(self)
        choose_button = IconButton("line/folder-open-line.svg", "Выбрать папку")
        self._path_label = ElidedLabel()
        self._open_box = QCheckBox("После экспорта открыть эту папку в библиотеке")
        self._open_box.setChecked(stored.get("open", True))
        buttons = QDialogButtonBox()
        self._export_button = QPushButton("Экспортировать")
        buttons.addButton(self._export_button, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Отмена", QDialogButtonBox.ButtonRole.RejectRole)

        main_layout = QVBoxLayout(self)
        main_layout.addWidget(QLabel("Куда сохранить по одной копии каждого стиха?"))
        for key, button in self._buttons.items():
            group.addButton(button)
            button.toggled.connect(self._refresh)
            if key == "custom":
                custom_layout = QHBoxLayout()
                custom_layout.addWidget(button, 1)
                custom_layout.addWidget(choose_button)
                main_layout.addLayout(custom_layout)
            else:
                main_layout.addWidget(button)
        main_layout.addWidget(self._path_label)
        main_layout.addWidget(QLabel("Существующие файлы не заменяются: новые получают номер (2)."))
        main_layout.addWidget(self._open_box)
        main_layout.addWidget(buttons)
        self.setSizeGripEnabled(False)
        self.setFixedSize(self.sizeHint())

        self._buttons["source"].setEnabled(source_root is not None)
        choice = stored.get("target", "source")
        if choice not in self._buttons or not self._buttons[choice].isEnabled():
            choice = "program"
        self._buttons[choice].setChecked(True)

        choose_button.clicked.connect(self._choose_folder)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

    def folder(self) -> Path | None:
        """The chosen export folder."""
        return self._folders[self._target()]

    def open_in_library(self) -> bool:
        """True when the folder should be shown in the library afterwards."""
        return self._open_box.isChecked()

    def accept(self):
        """Remember the choice."""
        ui_state.set(
            "export",
            {
                "target": self._target(),
                "folder": str(self._custom_folder) if self._custom_folder else "",
                "open": self.open_in_library(),
            },
        )
        super().accept()

    def _target(self) -> str:
        return next(key for key, button in self._buttons.items() if button.isChecked())

    def _choose_folder(self) -> None:
        start = str(self._custom_folder or self._folders["source"] or get_exports_dir())
        folder = QFileDialog.getExistingDirectory(self, "Папка для экспорта", start)
        if not folder:
            return
        self._custom_folder = self._folders["custom"] = Path(folder)
        self._buttons["custom"].setChecked(True)
        self._refresh()

    def _refresh(self) -> None:
        if not any(button.isChecked() for button in self._buttons.values()):
            return
        folder = self.folder()
        self._path_label.set_full_text(str(folder) if folder else "Папка не выбрана")
        self._export_button.setEnabled(folder is not None)
