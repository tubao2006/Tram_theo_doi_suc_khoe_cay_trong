"""
app/crop_dialog.py — Hộp thoại Thêm / Sửa / Xóa hồ sơ cây trồng lưu trong SQLite.
"""
from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from app.database import DatabaseManager


class CropEditDialog(QDialog):
    """Hộp thoại thêm mới hoặc chỉnh sửa 1 hồ sơ cây trồng."""

    def __init__(self, parent=None, crop: dict[str, Any] | None = None) -> None:
        super().__init__(parent)
        self.crop = crop
        self.setWindowTitle("Sửa hồ sơ cây trồng" if crop else "Thêm hồ sơ cây trồng mới")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        self.txt_name = QLineEdit()
        self.txt_name.setPlaceholderText("Ví dụ: Hoa hồng, Nha đam, Sầu riêng...")

        self.spin_soil_on = QDoubleSpinBox()
        self.spin_soil_on.setRange(5.0, 80.0)
        self.spin_soil_on.setSingleStep(1.0)
        self.spin_soil_on.setSuffix(" %")
        self.spin_soil_on.setValue(35.0)

        self.spin_soil_off = QDoubleSpinBox()
        self.spin_soil_off.setRange(15.0, 95.0)
        self.spin_soil_off.setSingleStep(1.0)
        self.spin_soil_off.setSuffix(" %")
        self.spin_soil_off.setValue(65.0)

        self.spin_temp_max = QDoubleSpinBox()
        self.spin_temp_max.setRange(15.0, 50.0)
        self.spin_temp_max.setSingleStep(0.5)
        self.spin_temp_max.setSuffix(" °C")
        self.spin_temp_max.setValue(32.0)

        self.spin_light_min = QSpinBox()
        self.spin_light_min.setRange(0, 100000)
        self.spin_light_min.setSingleStep(500)
        self.spin_light_min.setSuffix(" lx")
        self.spin_light_min.setValue(8000)

        self.spin_light_max = QSpinBox()
        self.spin_light_max.setRange(1000, 120000)
        self.spin_light_max.setSingleStep(1000)
        self.spin_light_max.setSuffix(" lx")
        self.spin_light_max.setValue(35000)

        self.txt_note = QLineEdit()
        self.txt_note.setPlaceholderText("Ghi chú đặc tính cây trồng (tùy chọn)")

        if crop:
            self.txt_name.setText(str(crop["name"]))
            if crop.get("is_default"):
                self.txt_name.setEnabled(False)
            self.spin_soil_on.setValue(float(crop["soil_min"]))
            self.spin_soil_off.setValue(float(crop["soil_max"]))
            self.spin_temp_max.setValue(float(crop["temp_max"]))
            self.spin_light_min.setValue(int(crop["light_min"]))
            self.spin_light_max.setValue(int(crop["light_max"]))
            self.txt_note.setText(str(crop.get("note", "") or ""))

        form.addRow("Tên cây trồng:", self.txt_name)
        form.addRow("Ngưỡng bật bơm (<):", self.spin_soil_on)
        form.addRow("Ngưỡng tắt bơm (>):", self.spin_soil_off)
        form.addRow("Nhiệt độ tối đa:", self.spin_temp_max)
        form.addRow("Ánh sáng tối thiểu:", self.spin_light_min)
        form.addRow("Ánh sáng tối đa:", self.spin_light_max)
        form.addRow("Ghi chú:", self.txt_note)
        layout.addLayout(form)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = QPushButton("Hủy")
        btn_save = QPushButton("Lưu hồ sơ")
        btn_save.setObjectName("btnDialogPrimary")
        btn_cancel.clicked.connect(self.reject)
        btn_save.clicked.connect(self._validate_and_accept)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        layout.addLayout(btn_row)

    def _validate_and_accept(self) -> None:
        if not self.txt_name.text().strip():
            QMessageBox.warning(self, "Thiếu thông tin", "Vui lòng nhập tên cây trồng.")
            return
        if self.spin_soil_on.value() >= self.spin_soil_off.value():
            QMessageBox.warning(self, "Ngưỡng chưa hợp lệ", "Ngưỡng bật bơm phải nhỏ hơn ngưỡng tắt bơm.")
            return
        if self.spin_light_min.value() >= self.spin_light_max.value():
            QMessageBox.warning(self, "Ngưỡng chưa hợp lệ", "Ánh sáng tối thiểu phải nhỏ hơn ánh sáng tối đa.")
            return
        self.accept()

    def get_values(self) -> dict[str, Any]:
        return {
            "name": self.txt_name.text().strip(),
            "soil_min": round(self.spin_soil_on.value(), 1),
            "soil_max": round(self.spin_soil_off.value(), 1),
            "temp_max": round(self.spin_temp_max.value(), 1),
            "light_min": int(self.spin_light_min.value()),
            "light_max": int(self.spin_light_max.value()),
            "note": self.txt_note.text().strip(),
        }


class CropManagerDialog(QDialog):
    """Hộp thoại quản lý toàn bộ hồ sơ cây trồng (Thêm / Sửa / Xóa / Chọn dùng)."""

    def __init__(self, db: DatabaseManager, parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self.selected_crop_id: int | None = None
        self.changed = False

        self.setWindowTitle("Quản lý hồ sơ cây trồng")
        self.resize(760, 440)

        layout = QVBoxLayout(self)
        hint = QLabel("Chọn cây mặc định hoặc thêm hồ sơ cây trồng mới. Các cây mặc định không thể xóa nhưng có thể chỉnh ngưỡng.")
        hint.setStyleSheet("color:#475569; font-size:11px;")
        layout.addWidget(hint)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["ID", "Tên cây", "Bật (<%)", "Tắt (>%)", "Nhiệt max", "Ánh sáng (lx)", "Loại"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for c in (2, 3, 4, 5, 6):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.table)

        btn_row = QHBoxLayout()
        btn_add = QPushButton("+ Thêm mới")
        btn_add.setObjectName("btnDialogPrimary")
        btn_edit = QPushButton("Sửa ngưỡng")
        btn_del = QPushButton("Xóa cây chọn")
        btn_del.setObjectName("btnDialogDanger")
        btn_use = QPushButton("Áp dụng cây đang chọn")
        btn_close = QPushButton("Đóng")

        btn_add.clicked.connect(self._on_add)
        btn_edit.clicked.connect(self._on_edit)
        btn_del.clicked.connect(self._on_delete)
        btn_use.clicked.connect(self._on_use)
        btn_close.clicked.connect(self.accept)

        btn_row.addWidget(btn_add)
        btn_row.addWidget(btn_edit)
        btn_row.addWidget(btn_del)
        btn_row.addStretch()
        btn_row.addWidget(btn_use)
        btn_row.addWidget(btn_close)
        layout.addLayout(btn_row)

        self._reload_table()

    def _reload_table(self) -> None:
        crops = self.db.get_crops()
        self.table.setRowCount(len(crops))
        for r, c in enumerate(crops):
            it_id = QTableWidgetItem(str(c["id"]))
            it_id.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(r, 0, it_id)
            self.table.setItem(r, 1, QTableWidgetItem(c["name"]))
            self.table.setItem(r, 2, QTableWidgetItem(f"{c['soil_min']:.1f}"))
            self.table.setItem(r, 3, QTableWidgetItem(f"{c['soil_max']:.1f}"))
            self.table.setItem(r, 4, QTableWidgetItem(f"{c['temp_max']:.1f} °C"))
            self.table.setItem(r, 5, QTableWidgetItem(f"{c['light_min']:,} – {c['light_max']:,}"))
            it_type = QTableWidgetItem("Mặc định" if c["is_default"] else "Tùy chỉnh")
            it_type.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(r, 6, it_type)

    def _current_crop_id(self) -> int | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        it = self.table.item(row, 0)
        return int(it.text()) if it else None

    def _on_add(self) -> None:
        dlg = CropEditDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            vals = dlg.get_values()
            try:
                new_id = self.db.add_crop(**vals)
                self.selected_crop_id = new_id
                self.changed = True
                self._reload_table()
            except ValueError as exc:
                QMessageBox.warning(self, "Không thể thêm", str(exc))

    def _on_edit(self) -> None:
        cid = self._current_crop_id()
        if cid is None:
            QMessageBox.information(self, "Chọn hồ sơ", "Vui lòng chọn 1 cây trồng trong bảng.")
            return
        crop = self.db.get_crop_by_id(cid)
        if not crop:
            return
        dlg = CropEditDialog(self, crop=crop)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            vals = dlg.get_values()
            try:
                self.db.update_crop(cid, **vals)
                self.changed = True
                self._reload_table()
            except ValueError as exc:
                QMessageBox.warning(self, "Không thể cập nhật", str(exc))

    def _on_delete(self) -> None:
        cid = self._current_crop_id()
        if cid is None:
            QMessageBox.information(self, "Chọn hồ sơ", "Vui lòng chọn 1 cây trồng trong bảng.")
            return
        crop = self.db.get_crop_by_id(cid)
        if not crop:
            return
        if crop["is_default"]:
            QMessageBox.warning(self, "Không thể xóa", "Không thể xóa hồ sơ cây mặc định của hệ thống.")
            return
        ans = QMessageBox.question(
            self, "Xác nhận xóa",
            f"Bạn có chắc muốn xóa hồ sơ cây '{crop['name']}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            try:
                self.db.delete_crop(cid)
                self.changed = True
                self._reload_table()
            except ValueError as exc:
                QMessageBox.warning(self, "Lỗi xóa", str(exc))

    def _on_use(self) -> None:
        cid = self._current_crop_id()
        if cid is None:
            QMessageBox.information(self, "Chọn hồ sơ", "Vui lòng chọn 1 cây trồng để áp dụng.")
            return
        self.selected_crop_id = cid
        self.changed = True
        self.accept()
