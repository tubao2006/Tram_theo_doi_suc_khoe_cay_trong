"""
main.py — Điểm khởi chạy chính của SmartPlant Monitor.
Sinh viên: Bùi Ngọc Ái Vân | MSSV: 24119214
"""
from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtWidgets import QApplication

from app.main_controller import MainWindowController

BASE_DIR = Path(__file__).resolve().parent


def load_stylesheet(app: QApplication) -> None:
    qss_path = BASE_DIR / "ui" / "style.qss"
    if not qss_path.exists():
        return
    assets_posix = (BASE_DIR / "assets").resolve().as_posix()
    qss = qss_path.read_text(encoding="utf-8").replace("@ASSETS@", assets_posix)
    app.setStyleSheet(qss)


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("SmartPlant Monitor")
    app.setStyle("Fusion")
    load_stylesheet(app)

    win = MainWindowController(BASE_DIR)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
