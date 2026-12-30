"""
preview_ui.py — Xem trước nhanh giao diện SmartPlant Monitor (không cần SQLite/ML).
Chạy: python preview_ui.py
"""
from pathlib import Path
import sys
from PyQt6 import uic
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QMainWindow

BASE_DIR = Path(__file__).resolve().parent


class PreviewWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        uic.loadUi(str(BASE_DIR / "ui" / "main_window.ui"), self)
        icon_path = BASE_DIR / "assets" / "app_icon.svg"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.pages = [
            (self.btnNavOverview, 0, "Tổng quan hệ thống"),
            (self.btnNavControl, 1, "Điều khiển & Ngưỡng"),
            (self.btnNavCharts, 2, "Biểu đồ & Lịch sử"),
            (self.btnNavLogs, 3, "Nhật ký & Cảnh báo"),
            (self.btnNavMlWeather, 4, "ML & Thời tiết API"),
            (self.btnNavReports, 5, "Báo cáo & Cài đặt"),
        ]
        for btn, idx, title in self.pages:
            btn.clicked.connect(lambda _c, i=idx, t=title: (self.stackedWidget.setCurrentIndex(i), self.lblPageTitle.setText(t)))
        self.comboSidebarCrop.currentTextChanged.connect(lambda t: self.comboCropProfile.setCurrentText(t))
        self.comboCropProfile.currentTextChanged.connect(lambda t: self.comboSidebarCrop.setCurrentText(t))


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    qss_path = BASE_DIR / "ui" / "style.qss"
    if qss_path.exists():
        assets_posix = (BASE_DIR / "assets").resolve().as_posix()
        app.setStyleSheet(qss_path.read_text(encoding="utf-8").replace("@ASSETS@", assets_posix))
    win = PreviewWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
