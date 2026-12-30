"""
app/main_controller.py — Điều phối chính SmartPlant Monitor (6 trang).
Đồng bộ 2 chiều comboSidebarCrop <-> comboCropProfile, vòng lặp QTimer,
điều khiển Hysteresis + hoãn khi mưa + timeout chống ngập + lịch hẹn tưới,
QThread API Open-Meteo, scikit-learn ML, matplotlib charts và xuất Excel/PDF.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QDate, QTime, QTimer, Qt
from PyQt6.QtGui import QColor, QIcon
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QHeaderView,
    QMainWindow,
    QMessageBox,
    QTableWidgetItem,
)

from app import AUTHOR_LABEL
from app.charts import HistoryMainChart, MlTrendChart, OverviewMoistureChart, WeatherRainChart
from app.crop_dialog import CropEditDialog, CropManagerDialog
from app.database import DatabaseManager, FMT_DT
from app.exporter import export_excel_report, export_pdf_report
from app.ml_engine import PlantMLEngine
from app.simulator import SensorSimulator
from app.weather_api import WeatherWorker, build_irrigation_advice, parse_hourly_pairs


def _load_main_window_ui(window: QMainWindow, base_dir: Path) -> None:
    """Ưu tiên import ui/ui_main_window.py (từ pyuic6); nếu chưa build thì dùng uic.loadUi."""
    ui_py = base_dir / "ui" / "ui_main_window.py"
    if ui_py.exists():
        try:
            from ui.ui_main_window import Ui_MainWindow  # type: ignore[import-not-found]
            ui = Ui_MainWindow()
            ui.setupUi(window)
            for attr_name, attr_val in vars(ui).items():
                if not hasattr(window, attr_name):
                    setattr(window, attr_name, attr_val)
            window._ui = ui
            return
        except Exception:
            pass
    from PyQt6 import uic
    uic.loadUi(str(base_dir / "ui" / "main_window.ui"), window)


class MainWindowController(QMainWindow):
    def __init__(self, base_dir: Path) -> None:
        super().__init__()
        self.base_dir = base_dir
        _load_main_window_ui(self, base_dir)

        icon_path = base_dir / "assets" / "app_icon.svg"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        # Khởi tạo backend
        self.db = DatabaseManager(base_dir / "data" / "smartplant.db")
        self.active_crop: dict[str, Any] = self.db.get_active_crop()
        latest = self.db.get_latest_reading()
        self.simulator = SensorSimulator(latest)
        self.ml_engine = PlantMLEngine()

        # Trạng thái vận hành
        self.pump_on = False
        self.pump_started_at: datetime | None = None
        self.pump_mode = self.db.get_setting("pump_mode", "AUTO")
        self.last_weather: dict[str, Any] | None = None
        self.weather_worker: Any = None
        self.last_schedule_date: str = ""
        self.schedule_stop_at: datetime | None = None
        self.last_reading: dict[str, Any] = latest or {
            "soil_moisture": 42.5,
            "temperature": 29.4,
            "light_lux": 18500,
            "air_humidity": 68.0,
            "pump_state": 0,
            "source": "Mô phỏng",
            "timestamp": datetime.now().strftime(FMT_DT),
        }

        # Nhúng 4 biểu đồ matplotlib thay placeholder
        self._init_charts()
        self._configure_tables()
        self._load_settings_to_ui()
        self._populate_crop_combos(self.active_crop["id"])
        self._apply_crop_labels()
        self._wire_signals()

        # Huấn luyện ML lần đầu theo cây hiện tại
        self._train_ml(show_status=False)
        self._update_all_displays()
        self._refresh_overview_chart()
        self._refresh_history_chart()
        self._refresh_events_table()
        self._refresh_sensors_table()

        # Khôi phục cache thời tiết nếu có
        cached = self.db.get_weather_cache(self.comboCity.currentText())
        if cached:
            cached["from_cache"] = True
            self._apply_weather_to_ui(cached)

        # Bộ đếm thời gian cảm biến
        self.sensor_timer = QTimer(self)
        self.sensor_timer.timeout.connect(self._on_sensor_tick)
        self._apply_timer_interval()
        if self.chkAutoStartSim.isChecked():
            self.sensor_timer.start()

        # Bộ đếm đồng bộ API định kỳ (15 phút)
        self.api_timer = QTimer(self)
        self.api_timer.timeout.connect(self._on_auto_api_tick)
        self.api_timer.start(15 * 60 * 1000)

        # Gọi API lần đầu nền sau 1.2 giây để cửa sổ mở mượt ngay lập tức
        if self.chkUseRealTimeApi.isChecked():
            QTimer.singleShot(1200, self._fetch_weather_async)

        self._update_db_footer()
        self.lblFooterStatus.setText("Hệ thống sẵn sàng")

    # ---------------- SETUP CHARTS & TABLES ----------------
    def _init_charts(self) -> None:
        self.chart_overview = OverviewMoistureChart(self)
        self.overviewChartLayout.removeWidget(self.lblOverviewChartPlaceholder)
        self.lblOverviewChartPlaceholder.hide()
        self.overviewChartLayout.addWidget(self.chart_overview)

        self.chart_history = HistoryMainChart(self)
        self.mainChartLayout.removeWidget(self.lblMainChartPlaceholder)
        self.lblMainChartPlaceholder.hide()
        self.mainChartLayout.addWidget(self.chart_history)

        self.chart_weather = WeatherRainChart(self)
        self.weatherChartLayout.removeWidget(self.lblWeatherChartPlaceholder)
        self.lblWeatherChartPlaceholder.hide()
        self.weatherChartLayout.addWidget(self.chart_weather)

        self.chart_ml = MlTrendChart(self)
        self.mlChartLayout.removeWidget(self.lblMlChartPlaceholder)
        self.lblMlChartPlaceholder.hide()
        self.mlChartLayout.addWidget(self.chart_ml)

    def _configure_tables(self) -> None:
        for tbl in (self.tblEvents, self.tblSensors):
            tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            tbl.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            tbl.setAlternatingRowColors(True)
            tbl.verticalHeader().setVisible(False)

        he = self.tblEvents.horizontalHeader()
        he.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        he.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        he.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        he.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        he.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)

        hs = self.tblSensors.horizontalHeader()
        hs.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hs.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        for col in (2, 3, 4, 5):
            hs.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        hs.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)

    # ---------------- LOAD SETTINGS ----------------
    def _load_settings_to_ui(self) -> None:
        s = self.db.get_all_settings()
        station = s.get("station_name", "Nhà kính số 1")
        self.txtStationName.setText(station)
        self.lblStationName.setText(f"Trạm: {station}")

        interval_sec = int(s.get("sample_interval_sec", "3"))
        idx_map = {1: 0, 3: 1, 5: 2, 10: 3}
        self.comboSampleInterval.setCurrentIndex(idx_map.get(interval_sec, 1))
        self.chkAutoStartSim.setChecked(s.get("auto_start_sim", "1") == "1")
        self.chkUseRealTimeApi.setChecked(s.get("use_realtime_api", "1") == "1")

        city = s.get("city", "TP. Hồ Chí Minh")
        ci = self.comboCity.findText(city)
        if ci >= 0:
            self.comboCity.setCurrentIndex(ci)
        self.lblStationCity.setText(f"Khu vực: {self.comboCity.currentText()}")

        self.chkDelayOnRain.setChecked(s.get("delay_on_rain", "1") == "1")
        self.spinRainThreshold.setValue(int(s.get("rain_threshold", "60")))
        self.chkEnableTimeout.setChecked(s.get("enable_timeout", "1") == "1")
        self.spinPumpTimeout.setValue(int(s.get("pump_timeout_sec", "120")))
        self.chkEnableSchedule.setChecked(s.get("enable_schedule", "0") == "1")
        self.timeSchedule.setTime(QTime.fromString(s.get("schedule_time", "06:30"), "HH:mm"))
        self.spinScheduleDuration.setValue(int(s.get("schedule_duration_sec", "20")))

        is_auto = self.pump_mode != "MANUAL"
        self.radioAuto.setChecked(is_auto)
        self.radioManual.setChecked(not is_auto)
        self._update_pump_controls()

        today = QDate.currentDate()
        week_ago = today.addDays(-7)
        self.dateChartFrom.setDate(week_ago)
        self.dateChartTo.setDate(today)
        self.dateChartFrom.setEnabled(False)
        self.dateChartTo.setEnabled(False)
        self.dateReportFrom.setDate(week_ago)
        self.dateReportTo.setDate(today)

    # ---------------- WIRE SIGNALS ----------------
    def _wire_signals(self) -> None:
        self.pages = [
            (self.btnNavOverview, 0, "Tổng quan hệ thống"),
            (self.btnNavControl, 1, "Điều khiển & Ngưỡng"),
            (self.btnNavCharts, 2, "Biểu đồ & Lịch sử"),
            (self.btnNavLogs, 3, "Nhật ký & Cảnh báo"),
            (self.btnNavMlWeather, 4, "ML & Thời tiết API"),
            (self.btnNavReports, 5, "Báo cáo & Cài đặt"),
        ]
        for btn, idx, title in self.pages:
            btn.clicked.connect(lambda _checked, i=idx, t=title: self.switch_page(i, t))
        self.btnQuickGoControl.clicked.connect(lambda: (self.btnNavControl.setChecked(True), self.switch_page(1, "Điều khiển & Ngưỡng")))

        # Đồng bộ 2 chiều cây trồng
        self.comboSidebarCrop.currentIndexChanged.connect(lambda idx: self._on_crop_selected(self.comboSidebarCrop.itemData(idx)))
        self.comboCropProfile.currentIndexChanged.connect(lambda idx: self._on_crop_selected(self.comboCropProfile.itemData(idx)))
        self.btnAddCrop.clicked.connect(self._on_add_crop)
        self.btnManageCrops.clicked.connect(self._on_manage_crops)

        # Chế độ AUTO / MANUAL & bơm
        self.radioAuto.toggled.connect(self._on_mode_toggled)
        self.btnPumpOn.clicked.connect(lambda: self._set_pump_state(True, reason="Thao tác bật bơm thủ công (MANUAL)"))
        self.btnPumpOff.clicked.connect(lambda: self._set_pump_state(False, reason="Thao tác tắt bơm thủ công (MANUAL)"))

        # Lưu / khôi phục ngưỡng & cài đặt an toàn
        self.btnSaveThresholds.clicked.connect(self._on_save_thresholds)
        self.btnResetThresholds.clicked.connect(self._on_reset_thresholds)
        self.btnSaveSafety.clicked.connect(self._on_save_safety)

        # Mô phỏng cảm biến tay
        self.chkManualSim.toggled.connect(self._on_manual_sim_toggled)
        self.sliderSimSoil.valueChanged.connect(self._on_slider_changed)
        self.sliderSimTemp.valueChanged.connect(self._on_slider_changed)
        self.sliderSimLight.valueChanged.connect(self._on_slider_changed)
        self.sliderSimAirHum.valueChanged.connect(self._on_slider_changed)
        self.btnPresetDry.clicked.connect(lambda: self._apply_sim_preset(250, 325, 29000, 52))
        self.btnPresetNormal.clicked.connect(lambda: self._apply_sim_preset(500, 285, 19000, 68))
        self.btnPresetWet.clicked.connect(lambda: self._apply_sim_preset(800, 260, 12000, 82))
        self.btnInjectReading.clicked.connect(self._on_inject_reading)

        # Biểu đồ Trang 03
        self.comboChartRange.currentTextChanged.connect(self._on_chart_range_changed)
        self.comboChartMetric.currentTextChanged.connect(self._refresh_history_chart)
        self.btnRefreshChart.clicked.connect(self._refresh_history_chart)
        self.btnExportChartPng.clicked.connect(self._on_export_chart_png)

        # Bảng Nhật ký & Dữ liệu cảm biến Trang 04
        self.txtEventSearch.textChanged.connect(self._refresh_events_table)
        self.comboEventLevel.currentTextChanged.connect(self._refresh_events_table)
        self.btnRefreshEvents.clicked.connect(self._refresh_events_table)
        self.btnClearOldEvents.clicked.connect(self._on_clear_old_events)

        self.comboSensorLimit.currentTextChanged.connect(self._refresh_sensors_table)
        self.comboSensorSource.currentTextChanged.connect(self._refresh_sensors_table)
        self.btnRefreshSensors.clicked.connect(self._refresh_sensors_table)
        self.btnDeleteSensorRow.clicked.connect(self._on_delete_sensor_row)

        # API thời tiết & ML Trang 05
        self.comboCity.currentTextChanged.connect(self._on_city_changed)
        self.btnFetchWeather.clicked.connect(self._fetch_weather_async)
        self.btnTrainMl.clicked.connect(lambda: self._train_ml(show_status=True))
        self.btnRunMlPredict.clicked.connect(self._run_ml_prediction_and_display)

        # Báo cáo & Cài đặt Trang 06
        self.btnExportExcel.clicked.connect(self._on_export_excel)
        self.btnExportPdf.clicked.connect(self._on_export_pdf)
        self.btnSaveSettings.clicked.connect(self._on_save_settings)
        self.btnSeedSampleData.clicked.connect(self._on_seed_sample_data)
        self.btnBackupDb.clicked.connect(self._on_backup_db)
        self.btnRestoreDb.clicked.connect(self._on_restore_db)

    # ---------------- UI HELPERS ----------------
    def _set_badge(self, label, text: str, badge_style: str) -> None:
        label.setText(text)
        label.setProperty("badge", badge_style)
        label.style().unpolish(label)
        label.style().polish(label)

    def _set_progress_level(self, bar, value: int, level: str) -> None:
        bar.setValue(max(0, min(100, int(value))))
        bar.setProperty("level", level)
        bar.style().unpolish(bar)
        bar.style().polish(bar)

    def switch_page(self, index: int, title: str) -> None:
        self.stackedWidget.setCurrentIndex(index)
        self.lblPageTitle.setText(title)
        self.lblFooterStatus.setText(f"Đang mở: {title}")
        if index == 2:
            self._refresh_history_chart()
        elif index == 3:
            self._refresh_events_table()
            self._refresh_sensors_table()

    def _update_db_footer(self) -> None:
        st = self.db.get_stats()
        self.lblFooterDb.setText(f"|  SQLite: {st['readings']} mẫu · {st['crops']} cây ({st['size_kb']:.0f} KB)")

    # ---------------- CROP PROFILES SYNC ----------------
    def _populate_crop_combos(self, active_id: int) -> None:
        crops = self.db.get_crops()
        for cb in (self.comboSidebarCrop, self.comboCropProfile):
            cb.blockSignals(True)
            cb.clear()
            selected_idx = 0
            for idx, c in enumerate(crops):
                cb.addItem(c["name"], c["id"])
                if c["id"] == active_id:
                    selected_idx = idx
            cb.setCurrentIndex(selected_idx)
            cb.blockSignals(False)

    def _apply_crop_labels(self) -> None:
        c = self.active_crop
        self.spinSoilOn.setValue(float(c["soil_min"]))
        self.spinSoilOff.setValue(float(c["soil_max"]))
        self.spinTempMax.setValue(float(c["temp_max"]))
        self.spinLightMin.setValue(int(c["light_min"]))
        self.spinLightMax.setValue(int(c["light_max"]))

        self.lblQuickThresholdOn.setText(f"{c['soil_min']:.1f} %")
        self.lblQuickThresholdOff.setText(f"{c['soil_max']:.1f} %")
        self.lblKpiSoilRange.setText(f"Ngưỡng an toàn: {c['soil_min']:.0f}% – {c['soil_max']:.0f}% ({c['name']})")
        self.lblKpiTempRange.setText(f"Ngưỡng tối ưu: ≤ {c['temp_max']:.1f} °C")
        self.lblKpiLightRange.setText(f"Tối ưu: {c['light_min']:,} – {c['light_max']:,} lx")

    def _on_crop_selected(self, crop_id: Any) -> None:
        if crop_id is None:
            return
        crop = self.db.get_crop_by_id(int(crop_id))
        if not crop or crop["id"] == self.active_crop["id"]:
            return
        self.active_crop = crop
        self.db.set_active_crop(crop["id"])
        self._populate_crop_combos(crop["id"])
        self._apply_crop_labels()

        self.db.add_event(
            "INFO", "Cây trồng", self.pump_mode,
            f"Đã chuyển hồ sơ cây sang '{crop['name']}' (Bật < {crop['soil_min']:.1f}%, Tắt > {crop['soil_max']:.1f}%).",
        )
        self._train_ml(show_status=False)
        self._update_all_displays()
        self._refresh_overview_chart()
        self._refresh_history_chart()
        self._refresh_events_table()
        self.lblFooterStatus.setText(f"Đã chuyển sang cây: {crop['name']}")

    def _on_add_crop(self) -> None:
        dlg = CropEditDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            vals = dlg.get_values()
            try:
                new_id = self.db.add_crop(**vals)
                self.active_crop = self.db.get_crop_by_id(new_id)  # type: ignore[assignment]
                self.db.set_active_crop(new_id)
                self._populate_crop_combos(new_id)
                self._apply_crop_labels()
                self.db.add_event("INFO", "Cây trồng", self.pump_mode, f"Đã thêm hồ sơ cây mới: '{vals['name']}'.")
                self._train_ml(show_status=False)
                self._update_all_displays()
                self._refresh_overview_chart()
                self._update_db_footer()
                QMessageBox.information(self, "Đã thêm cây trồng", f"Đã lưu và áp dụng hồ sơ '{vals['name']}'.")
            except ValueError as exc:
                QMessageBox.warning(self, "Lỗi thêm cây", str(exc))

    def _on_manage_crops(self) -> None:
        dlg = CropManagerDialog(self.db, self)
        dlg.exec()
        if dlg.changed:
            target_id = dlg.selected_crop_id or self.active_crop["id"]
            crop = self.db.get_crop_by_id(target_id) or self.db.get_active_crop()
            self.active_crop = crop
            self.db.set_active_crop(crop["id"])
            self._populate_crop_combos(crop["id"])
            self._apply_crop_labels()
            self._train_ml(show_status=False)
            self._update_all_displays()
            self._refresh_overview_chart()
            self._refresh_history_chart()
            self._update_db_footer()

    # ---------------- PUMP & CONTROL LOGIC ----------------
    def _update_pump_controls(self) -> None:
        is_auto = self.pump_mode != "MANUAL"
        if is_auto:
            self._set_badge(self.lblHeaderModeBadge, "CHẾ ĐỘ: AUTO", "ok")
            self.btnPumpOn.setEnabled(False)
            self.btnPumpOff.setEnabled(False)
        else:
            self._set_badge(self.lblHeaderModeBadge, "CHẾ ĐỘ: MANUAL", "warn")
            # Khóa riêng từng nút theo trạng thái bơm thực tế
            self.btnPumpOn.setEnabled(not self.pump_on)
            self.btnPumpOff.setEnabled(self.pump_on)

        if self.pump_on:
            self._set_badge(self.lblPumpStateBadge, "ĐANG BẬT", "ok")
            self._set_badge(self.lblHeaderPumpBadge, "BƠM: BẬT", "ok")
        else:
            self._set_badge(self.lblPumpStateBadge, "TẮT", "muted")
            self._set_badge(self.lblHeaderPumpBadge, "BƠM: TẮT", "muted")

    def _on_mode_toggled(self, is_auto: bool) -> None:
        self.pump_mode = "AUTO" if is_auto else "MANUAL"
        self.db.set_setting("pump_mode", self.pump_mode)
        self.db.add_event("INFO", "Chế độ", self.pump_mode, f"Chuyển chế độ điều khiển máy bơm sang {self.pump_mode}.")
        self._update_pump_controls()
        self._refresh_events_table()

    def _set_pump_state(self, turn_on: bool, reason: str, level: str = "INFO") -> None:
        if turn_on == self.pump_on:
            return
        self.pump_on = turn_on
        now = datetime.now()
        if turn_on:
            self.pump_started_at = now
        else:
            self.pump_started_at = None
            self.schedule_stop_at = None
        ts_short = now.strftime("%H:%M:%S")
        action = "BẬT" if turn_on else "TẮT"
        self.lblQuickLastAction.setText(f"{ts_short} — {action} ({self.pump_mode})")
        self.db.add_event(level, "Máy bơm", self.pump_mode, f"{action} bơm: {reason}")
        self._update_pump_controls()
        self._refresh_events_table()

    def _evaluate_auto_and_safety(self, reading: dict[str, Any]) -> None:
        now = datetime.now()
        soil = float(reading["soil_moisture"])
        s_min = float(self.active_crop["soil_min"])
        s_max = float(self.active_crop["soil_max"])

        # 1. Bảo vệ timeout chống ngập (áp dụng cả AUTO lẫn SCHEDULE)
        if self.pump_on and self.chkEnableTimeout.isChecked() and self.pump_started_at:
            elapsed = (now - self.pump_started_at).total_seconds()
            limit = int(self.spinPumpTimeout.value())
            if elapsed >= limit and self.pump_mode == "AUTO":
                self._set_pump_state(
                    False, f"Tự ngắt an toàn sau {int(elapsed)} giây chạy liên tục (giới hạn {limit}s).", level="CRITICAL"
                )
                return

        # 2. Lịch hẹn tưới bổ sung
        if self.chkEnableSchedule.isChecked():
            if self.schedule_stop_at and now >= self.schedule_stop_at and self.pump_on:
                self._set_pump_state(False, "Hoàn tất thời lượng lịch hẹn tưới.", level="INFO")
                return
            today_str = now.strftime("%Y-%m-%d")
            sched_str = self.timeSchedule.time().toString("HH:mm")
            if now.strftime("%H:%M") == sched_str and self.last_schedule_date != today_str and not self.pump_on:
                self.last_schedule_date = today_str
                dur = int(self.spinScheduleDuration.value())
                self.schedule_stop_at = now + timedelta(seconds=dur)
                self._set_pump_state(True, f"Kích hoạt lịch hẹn tưới ({sched_str}, {dur} giây).", level="INFO")
                return

        if self.pump_mode != "AUTO":
            return

        # 3. Kiểm tra hoãn tưới khi API dự báo mưa cao
        rain_blocked = False
        if self.chkDelayOnRain.isChecked() and self.last_weather:
            rain_prob = float(self.last_weather.get("rain_prob_24h", 0))
            if rain_prob >= int(self.spinRainThreshold.value()):
                rain_blocked = True

        # 4. Logic Hysteresis
        if not self.pump_on and soil < s_min:
            if rain_blocked:
                self.lblFooterStatus.setText(
                    f"Hoãn tưới AUTO: đất khô ({soil:.1f}%) nhưng dự báo mưa {self.last_weather['rain_prob_24h']:.0f}%."
                )
            else:
                self._set_pump_state(
                    True,
                    f"Độ ẩm đất thấp ({soil:.1f}% < {s_min:.1f}%) cho cây {self.active_crop['name']}.",
                    level="WARNING",
                )
        elif self.pump_on and soil > s_max:
            self._set_pump_state(
                False,
                f"Độ ẩm đất đạt ngưỡng tắt ({soil:.1f}% > {s_max:.1f}%) cho cây {self.active_crop['name']}.",
                level="INFO",
            )

    # ---------------- SENSOR TICK & MANUAL SIM ----------------
    def _on_sensor_tick(self) -> None:
        out_t = self.last_weather.get("temperature") if self.last_weather else None
        out_h = self.last_weather.get("humidity") if self.last_weather else None
        sample = self.simulator.step(self.pump_on, outdoor_temp=out_t, outdoor_hum=out_h)
        ts = datetime.now().strftime(FMT_DT)
        sample["timestamp"] = ts
        sample["crop_name"] = self.active_crop["name"]
        self.db.add_reading(
            soil_moisture=sample["soil_moisture"],
            temperature=sample["temperature"],
            light_lux=sample["light_lux"],
            air_humidity=sample["air_humidity"],
            pump_state=sample["pump_state"],
            source=sample["source"],
            crop_name=sample["crop_name"],
            timestamp=ts,
        )
        self.last_reading = sample
        self._evaluate_auto_and_safety(sample)
        self._update_all_displays()
        self._refresh_overview_chart()
        self._update_db_footer()

        # Tự đồng bộ thanh trượt nếu không ở chế độ ghi đè tay
        if not self.chkManualSim.isChecked():
            self._sync_sliders_from_reading(sample)

    def _sync_sliders_from_reading(self, r: dict[str, Any]) -> None:
        pairs = [
            (self.sliderSimSoil, int(round(float(r["soil_moisture"]) * 10)), self.lblSimSoilVal, f"{float(r['soil_moisture']):.1f} %"),
            (self.sliderSimTemp, int(round(float(r["temperature"]) * 10)), self.lblSimTempVal, f"{float(r['temperature']):.1f} °C"),
            (self.sliderSimLight, int(r["light_lux"]), self.lblSimLightVal, f"{int(r['light_lux']):,} lx"),
            (self.sliderSimAirHum, int(round(float(r["air_humidity"]))), self.lblSimAirHumVal, f"{float(r['air_humidity']):.0f} %"),
        ]
        for sl, val, lbl, txt in pairs:
            sl.blockSignals(True)
            sl.setValue(max(sl.minimum(), min(sl.maximum(), val)))
            sl.blockSignals(False)
            lbl.setText(txt)

    def _on_manual_sim_toggled(self, enabled: bool) -> None:
        self.simulator.set_manual_override(enabled)
        self.lblStationSource.setText("Nguồn: Giả lập tay" if enabled else "Nguồn: Mô phỏng cảm biến")
        if enabled:
            self._on_slider_changed()

    def _on_slider_changed(self) -> None:
        soil = self.sliderSimSoil.value() / 10.0
        temp = self.sliderSimTemp.value() / 10.0
        light = self.sliderSimLight.value()
        hum = self.sliderSimAirHum.value()
        self.lblSimSoilVal.setText(f"{soil:.1f} %")
        self.lblSimTempVal.setText(f"{temp:.1f} °C")
        self.lblSimLightVal.setText(f"{light:,} lx")
        self.lblSimAirHumVal.setText(f"{hum} %")
        if self.chkManualSim.isChecked():
            self.simulator.set_manual_values(soil, temp, light, hum)
            self.last_reading = {
                "soil_moisture": soil,
                "temperature": temp,
                "light_lux": light,
                "air_humidity": float(hum),
                "pump_state": 1 if self.pump_on else 0,
                "source": "Giả lập tay",
                "timestamp": datetime.now().strftime(FMT_DT),
            }
            self._evaluate_auto_and_safety(self.last_reading)
            self._update_all_displays()

    def _apply_sim_preset(self, soil_10: int, temp_10: int, light: int, hum: int) -> None:
        self.chkManualSim.setChecked(True)
        self.sliderSimSoil.setValue(soil_10)
        self.sliderSimTemp.setValue(temp_10)
        self.sliderSimLight.setValue(light)
        self.sliderSimAirHum.setValue(hum)
        self._on_slider_changed()

    def _on_inject_reading(self) -> None:
        soil = self.sliderSimSoil.value() / 10.0
        temp = self.sliderSimTemp.value() / 10.0
        light = self.sliderSimLight.value()
        hum = float(self.sliderSimAirHum.value())
        ts = datetime.now().strftime(FMT_DT)
        self.db.add_reading(soil, temp, light, hum, self.pump_on, "Giả lập tay", self.active_crop["name"], ts)
        self.last_reading = {
            "soil_moisture": soil, "temperature": temp, "light_lux": light,
            "air_humidity": hum, "pump_state": 1 if self.pump_on else 0,
            "source": "Giả lập tay", "timestamp": ts,
        }
        self._evaluate_auto_and_safety(self.last_reading)
        self._update_all_displays()
        self._refresh_overview_chart()
        self._refresh_sensors_table()
        self._update_db_footer()
        self.lblFooterStatus.setText("Đã ghi 1 mẫu giả lập tay vào SQLite.")

    # ---------------- THRESHOLDS & SAFETY SAVE ----------------
    def _on_save_thresholds(self) -> None:
        s_on = round(self.spinSoilOn.value(), 1)
        s_off = round(self.spinSoilOff.value(), 1)
        t_max = round(self.spinTempMax.value(), 1)
        l_min = int(self.spinLightMin.value())
        l_max = int(self.spinLightMax.value())
        if s_on >= s_off:
            QMessageBox.warning(self, "Ngưỡng không hợp lệ", "Ngưỡng bật bơm phải nhỏ hơn ngưỡng tắt bơm.")
            return
        if l_min >= l_max:
            QMessageBox.warning(self, "Ngưỡng không hợp lệ", "Ánh sáng tối thiểu phải nhỏ hơn ánh sáng tối đa.")
            return
        self.db.update_crop(self.active_crop["id"], soil_min=s_on, soil_max=s_off, temp_max=t_max, light_min=l_min, light_max=l_max)
        self.active_crop = self.db.get_crop_by_id(self.active_crop["id"])  # type: ignore[assignment]
        self._apply_crop_labels()
        self.db.add_event("INFO", "Ngưỡng", self.pump_mode, f"Cập nhật ngưỡng cây {self.active_crop['name']}: {s_on:.1f}–{s_off:.1f}%, nhiệt ≤ {t_max:.1f}°C.")
        self._train_ml(show_status=False)
        self._update_all_displays()
        self._refresh_overview_chart()
        self._refresh_history_chart()
        QMessageBox.information(self, "Đã lưu ngưỡng", f"Đã lưu ngưỡng vận hành cho cây '{self.active_crop['name']}'.")

    def _on_reset_thresholds(self) -> None:
        ok = self.db.reset_default_crop(self.active_crop["id"])
        if ok:
            self.active_crop = self.db.get_crop_by_id(self.active_crop["id"])  # type: ignore[assignment]
            self._apply_crop_labels()
            self._train_ml(show_status=False)
            self._update_all_displays()
            self._refresh_overview_chart()
            QMessageBox.information(self, "Đã khôi phục", f"Đã khôi phục ngưỡng mặc định cho cây '{self.active_crop['name']}'.")
        else:
            QMessageBox.information(self, "Cây tùy chỉnh", "Hồ sơ này do bạn tự tạo nên không có giá trị gốc để khôi phục.")

    def _on_save_safety(self) -> None:
        self.db.set_setting("delay_on_rain", "1" if self.chkDelayOnRain.isChecked() else "0")
        self.db.set_setting("rain_threshold", str(self.spinRainThreshold.value()))
        self.db.set_setting("enable_timeout", "1" if self.chkEnableTimeout.isChecked() else "0")
        self.db.set_setting("pump_timeout_sec", str(self.spinPumpTimeout.value()))
        self.db.set_setting("enable_schedule", "1" if self.chkEnableSchedule.isChecked() else "0")
        self.db.set_setting("schedule_time", self.timeSchedule.time().toString("HH:mm"))
        self.db.set_setting("schedule_duration_sec", str(self.spinScheduleDuration.value()))
        self.db.add_event("INFO", "An toàn", self.pump_mode, "Đã cập nhật cài đặt bảo vệ an toàn & lịch hẹn tưới.")
        QMessageBox.information(self, "Đã lưu cài đặt", "Đã lưu cấu hình an toàn & lịch hẹn tưới vào SQLite.")

    # ---------------- DISPLAY UPDATES ----------------
    def _update_all_displays(self) -> None:
        r = self.last_reading
        c = self.active_crop
        soil = float(r["soil_moisture"])
        temp = float(r["temperature"])
        light = int(r["light_lux"])
        hum = float(r["air_humidity"])

        self.lblKpiSoilValue.setText(f"{soil:.1f} %")
        self.lblKpiTempValue.setText(f"{temp:.1f} °C")
        self.lblKpiLightValue.setText(f"{light:,} lx")
        self.lblKpiAirHumValue.setText(f"{hum:.0f} %")

        if soil < float(c["soil_min"]):
            self._set_badge(self.lblKpiSoilStatus, "Đất khô", "danger")
        elif soil > float(c["soil_max"]):
            self._set_badge(self.lblKpiSoilStatus, "Quá ẩm", "warn")
        else:
            self._set_badge(self.lblKpiSoilStatus, "Bình thường", "ok")

        if temp > float(c["temp_max"]):
            self._set_badge(self.lblKpiTempStatus, "Nhiệt cao", "danger")
        else:
            self._set_badge(self.lblKpiTempStatus, "Ổn định", "ok")

        if light < int(c["light_min"]):
            self._set_badge(self.lblKpiLightStatus, "Thiếu sáng", "warn")
        elif light > int(c["light_max"]):
            self._set_badge(self.lblKpiLightStatus, "Nắng gắt", "warn")
        else:
            self._set_badge(self.lblKpiLightStatus, "Đủ sáng", "ok")

        self._set_badge(self.lblKpiAirHumStatus, "Ổn định" if 45 <= hum <= 85 else "Lưu ý", "ok" if 45 <= hum <= 85 else "warn")

        ts_str = str(r.get("timestamp", datetime.now().strftime(FMT_DT)))
        self.lblFooterUpdated.setText(f"|  Cập nhật: {ts_str[-8:]}")
        self._run_ml_prediction_and_display()

    # ---------------- ML ----------------
    def _train_ml(self, show_status: bool = False) -> None:
        readings = self.db.get_readings(limit=400, ascending=True)
        metrics = self.ml_engine.train(readings, self.active_crop)
        self.lblMlMetrics.setText(
            f"Accuracy: {metrics['accuracy']:.1f}%  |  MAE: {metrics['mae']:.2f}%  |  Mẫu huấn luyện: {metrics['n_samples']}"
        )
        self.chart_ml.update_data(self.ml_engine, self.active_crop)
        if show_status:
            self._run_ml_prediction_and_display()
            QMessageBox.information(
                self, "Huấn luyện hoàn tất",
                f"Đã huấn luyện lại mô hình cho cây '{self.active_crop['name']}'.\n"
                f"Accuracy: {metrics['accuracy']:.1f}%  |  MAE hồi quy: {metrics['mae']:.2f}%",
            )

    def _run_ml_prediction_and_display(self) -> None:
        r = self.last_reading
        res = self.ml_engine.predict(
            float(r["soil_moisture"]), float(r["temperature"]),
            float(r["light_lux"]), float(r["air_humidity"]), self.active_crop,
        )
        self.lblOverviewMlStatus.setText(f"Dự đoán: {res['label']} (Độ tin cậy: {res['confidence']}%)")
        self._set_progress_level(self.progressHealthScore, res["health_score"], res["level"])
        self.progressHealthScore.setFormat(f"Chỉ số sức khỏe: {res['health_score']}%")
        self.lblOverviewMlSummary.setText(f"{res['reasons']} {res['eta_text']}.")

        self.lblMlClassResult.setText(f"Trạng thái dự đoán: {res['label']} ({self.active_crop['name']})")
        self._set_progress_level(self.progressMlConfidence, res["confidence"], res["level"])
        self.progressMlConfidence.setFormat(f"Độ tin cậy: {res['confidence']}%")
        self.lblMlClassReasons.setText(f"Lý do: {res['reasons']}")
        self.lblMlRegResult.setText(f"Tốc độ thay đổi: {res['slope_per_hour']:+.2f} %/giờ  |  {res['eta_text']}")

    # ---------------- CHARTS ----------------
    def _refresh_overview_chart(self) -> None:
        start_dt = (datetime.now() - timedelta(hours=24)).strftime(FMT_DT)
        rows = self.db.get_readings(start_dt=start_dt, ascending=True)
        if not rows:
            rows = self.db.get_readings(limit=60, ascending=True)
        self.chart_overview.update_data(rows, self.active_crop)

    def _on_chart_range_changed(self, text: str) -> None:
        custom = text == "Tùy chọn ngày"
        self.dateChartFrom.setEnabled(custom)
        self.dateChartTo.setEnabled(custom)
        if not custom:
            self._refresh_history_chart()

    def _get_chart_readings(self) -> list[dict[str, Any]]:
        now = datetime.now()
        rng_txt = self.comboChartRange.currentText()
        if rng_txt == "1 giờ qua":
            start = (now - timedelta(hours=1)).strftime(FMT_DT)
            end = now.strftime(FMT_DT)
        elif rng_txt == "24 giờ qua":
            start = (now - timedelta(hours=24)).strftime(FMT_DT)
            end = now.strftime(FMT_DT)
        elif rng_txt == "7 ngày qua":
            start = (now - timedelta(days=7)).strftime(FMT_DT)
            end = now.strftime(FMT_DT)
        elif rng_txt == "30 ngày qua":
            start = (now - timedelta(days=30)).strftime(FMT_DT)
            end = now.strftime(FMT_DT)
        else:
            start = self.dateChartFrom.date().toString("yyyy-MM-dd") + " 00:00:00"
            end = self.dateChartTo.date().toString("yyyy-MM-dd") + " 23:59:59"
        return self.db.get_readings(start_dt=start, end_dt=end, ascending=True)

    def _refresh_history_chart(self) -> None:
        rows = self._get_chart_readings()
        metric = self.comboChartMetric.currentText()
        self.chart_history.update_data(rows, metric, self.active_crop)

        if rows:
            key_map = {
                "Độ ẩm đất (%)": ("soil_moisture", "%"),
                "Nhiệt độ (°C)": ("temperature", "°C"),
                "Ánh sáng (lux)": ("light_lux", "lx"),
                "Độ ẩm không khí (%)": ("air_humidity", "%"),
                "Tổng hợp 4 thông số": ("soil_moisture", "%"),
            }
            col, unit = key_map.get(metric, ("soil_moisture", "%"))
            vals = [float(r[col]) for r in rows]
            if unit == "lx":
                self.lblStatAvg.setText(f"{sum(vals)/len(vals):,.0f} {unit}")
                self.lblStatMax.setText(f"{max(vals):,.0f} {unit}")
                self.lblStatMin.setText(f"{min(vals):,.0f} {unit}")
            else:
                self.lblStatAvg.setText(f"{sum(vals)/len(vals):.1f} {unit}")
                self.lblStatMax.setText(f"{max(vals):.1f} {unit}")
                self.lblStatMin.setText(f"{min(vals):.1f} {unit}")
            # Đếm số lần chuyển từ TẮT sang BẬT
            switches = 0
            prev = 0
            for r in rows:
                cur = 1 if r.get("pump_state") else 0
                if cur == 1 and prev == 0:
                    switches += 1
                prev = cur
            self.lblStatPumpCount.setText(f"{switches} lần")
        else:
            for lbl in (self.lblStatAvg, self.lblStatMax, self.lblStatMin, self.lblStatPumpCount):
                lbl.setText("--")

    def _on_export_chart_png(self) -> None:
        default_name = f"SmartPlant_Chart_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        path, _ = QFileDialog.getSaveFileName(self, "Lưu ảnh biểu đồ PNG", default_name, "PNG Image (*.png)")
        if path:
            self.chart_history.save_png(path, dpi=160)
            self.lblFooterStatus.setText(f"Đã xuất ảnh biểu đồ: {Path(path).name}")
            QMessageBox.information(self, "Thành công", f"Đã lưu ảnh biểu đồ tại:\n{path}")

    # ---------------- TABLES PAGE 04 ----------------
    def _refresh_events_table(self) -> None:
        rows = self.db.get_events(
            level=self.comboEventLevel.currentText(),
            keyword=self.txtEventSearch.text().strip() or None,
            limit=300,
        )
        self.tblEvents.setRowCount(len(rows))
        bg_map = {"CRITICAL": QColor("#FEE2E2"), "WARNING": QColor("#FEF3C7"), "INFO": QColor("#DCFCE7")}
        fg_map = {"CRITICAL": QColor("#991B1B"), "WARNING": QColor("#92400E"), "INFO": QColor("#166534")}
        for r, ev in enumerate(rows):
            self.tblEvents.setItem(r, 0, QTableWidgetItem(str(ev["timestamp"])))
            lvl = str(ev["level"]).upper()
            it_lvl = QTableWidgetItem(lvl)
            it_lvl.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if lvl in bg_map:
                it_lvl.setBackground(bg_map[lvl])
                it_lvl.setForeground(fg_map[lvl])
            self.tblEvents.setItem(r, 1, it_lvl)
            self.tblEvents.setItem(r, 2, QTableWidgetItem(str(ev["category"])))
            it_mode = QTableWidgetItem(str(ev["mode"]))
            it_mode.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tblEvents.setItem(r, 3, it_mode)
            self.tblEvents.setItem(r, 4, QTableWidgetItem(str(ev["message"])))

    def _on_clear_old_events(self) -> None:
        ans = QMessageBox.question(
            self, "Xóa nhật ký cũ",
            "Xóa các dòng nhật ký cũ hơn 7 ngày (hoặc chỉ giữ lại 30 dòng mới nhất)?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            deleted = self.db.clear_old_events(keep_days=7)
            self._refresh_events_table()
            self._update_db_footer()
            QMessageBox.information(self, "Đã dọn nhật ký", f"Đã xóa {deleted} dòng nhật ký cũ.")

    def _refresh_sensors_table(self) -> None:
        lim_txt = self.comboSensorLimit.currentText()
        lim = None if lim_txt == "Tất cả" else int(lim_txt.split()[0])
        rows = self.db.get_readings(source=self.comboSensorSource.currentText(), limit=lim, ascending=False)
        self.tblSensors.setRowCount(len(rows))
        for r, item in enumerate(rows):
            it_id = QTableWidgetItem(str(item["id"]))
            it_id.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tblSensors.setItem(r, 0, it_id)
            self.tblSensors.setItem(r, 1, QTableWidgetItem(str(item["timestamp"])))
            self.tblSensors.setItem(r, 2, QTableWidgetItem(f"{float(item['soil_moisture']):.1f}"))
            self.tblSensors.setItem(r, 3, QTableWidgetItem(f"{float(item['temperature']):.1f}"))
            self.tblSensors.setItem(r, 4, QTableWidgetItem(f"{int(item['light_lux']):,}"))
            self.tblSensors.setItem(r, 5, QTableWidgetItem(f"{float(item['air_humidity']):.1f}"))
            pump_txt = "BẬT" if item["pump_state"] else "TẮT"
            self.tblSensors.setItem(r, 6, QTableWidgetItem(f"{pump_txt} · {item['source']}"))

    def _on_delete_sensor_row(self) -> None:
        row = self.tblSensors.currentRow()
        if row < 0:
            QMessageBox.information(self, "Chọn dòng", "Vui lòng chọn 1 dòng dữ liệu cảm biến để xóa.")
            return
        rid = int(self.tblSensors.item(row, 0).text())
        self.db.delete_reading(rid)
        self._refresh_sensors_table()
        self._refresh_overview_chart()
        self._update_db_footer()

    # ---------------- WEATHER API (QTHREAD) ----------------
    def _on_city_changed(self, city: str) -> None:
        self.lblStationCity.setText(f"Khu vực: {city}")
        self.db.set_setting("city", city)
        cached = self.db.get_weather_cache(city)
        if cached:
            cached["from_cache"] = True
            self._apply_weather_to_ui(cached)

    def _on_auto_api_tick(self) -> None:
        if self.chkUseRealTimeApi.isChecked():
            self._fetch_weather_async()

    def _fetch_weather_async(self) -> None:
        if WeatherWorker is None:
            return
        if self.weather_worker is not None and self.weather_worker.isRunning():
            return
        city = self.comboCity.currentText()
        self.btnFetchWeather.setEnabled(False)
        self.btnFetchWeather.setText("Đang gọi...")
        self._set_badge(self.lblHeaderApiBadge, "API: Đang đồng bộ...", "info")

        self.weather_worker = WeatherWorker(city, self)
        self.weather_worker.weather_ready.connect(self._on_weather_ready)
        self.weather_worker.weather_error.connect(self._on_weather_error)
        self.weather_worker.start()

    def _on_weather_ready(self, data: dict[str, Any]) -> None:
        self.btnFetchWeather.setEnabled(True)
        self.btnFetchWeather.setText("Cập nhật API")
        self.db.save_weather_cache(data)
        self._apply_weather_to_ui(data)
        self._set_badge(self.lblHeaderApiBadge, "API: Trực tuyến", "ok")
        self.db.add_event("INFO", "Weather API", self.pump_mode, f"Cập nhật thời tiết {data['city']}: {data['temperature']}°C, mưa 24h {data['rain_prob_24h']:.0f}%.")

    def _on_weather_error(self, city: str, err: str) -> None:
        self.btnFetchWeather.setEnabled(True)
        self.btnFetchWeather.setText("Cập nhật API")
        cached = self.db.get_weather_cache(city)
        if cached:
            cached["from_cache"] = True
            self._apply_weather_to_ui(cached)
            self._set_badge(self.lblHeaderApiBadge, "API: Cache offline", "warn")
            self.lblWeatherSourceBadge.setText(f"Nguồn: Cache SQLite (mất mạng — {cached['updated_at']})")
        else:
            self._set_badge(self.lblHeaderApiBadge, "API: Mất kết nối", "danger")
            self.lblWeatherSourceBadge.setText(f"Nguồn: Không gọi được API ({err[:60]})")

    def _apply_weather_to_ui(self, data: dict[str, Any]) -> None:
        self.last_weather = data
        self.lblWeatherTemp.setText(f"{float(data.get('temperature', 0)):.1f} °C")
        self.lblWeatherHumidity.setText(f"{float(data.get('humidity', 0)):.0f} %")
        self.lblWeatherRainProb.setText(f"{float(data.get('rain_prob_24h', 0)):.0f} %")
        self.lblWeatherWind.setText(f"{float(data.get('wind_speed', 0)):.1f} km/h")
        self.lblWeatherUpdatedAt.setText(str(data.get("updated_at", "--")))
        src = "Cache SQLite" if data.get("from_cache") else "Open-Meteo API (trực tuyến)"
        self.lblWeatherSourceBadge.setText(f"Nguồn: {src} · {data['city']}")
        advice = build_irrigation_advice(
            float(data.get("rain_prob_24h", 0)),
            int(self.spinRainThreshold.value()),
            float(data.get("temperature", 0)),
        )
        self.lblWeatherRecommendation.setText(advice)
        hourly = parse_hourly_pairs(data.get("hourly_json"))
        self.chart_weather.update_data(hourly, int(self.spinRainThreshold.value()), data["city"])

    # ---------------- REPORTS & SETTINGS PAGE 06 ----------------
    def _gather_report_data(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str, str]:
        d_from = self.dateReportFrom.date().toString("yyyy-MM-dd")
        d_to = self.dateReportTo.date().toString("yyyy-MM-dd")
        start_dt = d_from + " 00:00:00"
        end_dt = d_to + " 23:59:59"
        scope = self.comboReportScope.currentText()
        readings = [] if scope == "Chỉ sự kiện & cảnh báo" else self.db.get_readings(start_dt=start_dt, end_dt=end_dt, ascending=True)
        events = [] if scope == "Chỉ lịch sử cảm biến" else self.db.get_events(start_dt=start_dt, end_dt=end_dt, limit=1000)
        return readings, events, d_from, d_to

    def _on_export_excel(self) -> None:
        default_name = f"BaoCao_SmartPlant_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        path, _ = QFileDialog.getSaveFileName(self, "Xuất báo cáo Excel", default_name, "Excel Workbook (*.xlsx)")
        if not path:
            return
        try:
            readings, events, d_from, d_to = self._gather_report_data()
            export_excel_report(
                path, readings, events, self.active_crop,
                self.txtStationName.text().strip() or "Nhà kính số 1",
                d_from, d_to,
                include_student_info=self.chkIncludeStudentInfo.isChecked(),
            )
            self.lblExportStatus.setText(f"Đã xuất Excel: {Path(path).name} ({len(readings)} mẫu, {len(events)} sự kiện)")
            QMessageBox.information(self, "Xuất Excel thành công", f"Đã lưu báo cáo Excel tại:\n{path}")
        except Exception as exc:
            QMessageBox.critical(self, "Lỗi xuất Excel", str(exc))

    def _on_export_pdf(self) -> None:
        default_name = f"BaoCao_SmartPlant_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
        path, _ = QFileDialog.getSaveFileName(self, "Xuất báo cáo PDF", default_name, "PDF Document (*.pdf)")
        if not path:
            return
        try:
            readings, events, d_from, d_to = self._gather_report_data()
            export_pdf_report(
                path, readings, events, self.active_crop,
                self.txtStationName.text().strip() or "Nhà kính số 1",
                d_from, d_to,
                include_chart=self.chkIncludeChartPdf.isChecked(),
                include_student_info=self.chkIncludeStudentInfo.isChecked(),
            )
            self.lblExportStatus.setText(f"Đã xuất PDF: {Path(path).name} ({len(readings)} mẫu, {len(events)} sự kiện)")
            QMessageBox.information(self, "Xuất PDF thành công", f"Đã lưu báo cáo PDF tại:\n{path}")
        except Exception as exc:
            QMessageBox.critical(self, "Lỗi xuất PDF", str(exc))

    def _apply_timer_interval(self) -> None:
        sec_map = {0: 1, 1: 3, 2: 5, 3: 10}
        sec = sec_map.get(self.comboSampleInterval.currentIndex(), 3)
        self.sensor_timer.setInterval(sec * 1000)
        self.lblFooterInterval.setText(f"|  Chu kỳ: {sec} giây")

    def _on_save_settings(self) -> None:
        station = self.txtStationName.text().strip() or "Nhà kính số 1"
        sec_map = {0: 1, 1: 3, 2: 5, 3: 10}
        sec = sec_map.get(self.comboSampleInterval.currentIndex(), 3)
        self.db.set_setting("station_name", station)
        self.db.set_setting("sample_interval_sec", str(sec))
        self.db.set_setting("auto_start_sim", "1" if self.chkAutoStartSim.isChecked() else "0")
        self.db.set_setting("use_realtime_api", "1" if self.chkUseRealTimeApi.isChecked() else "0")
        self.lblStationName.setText(f"Trạm: {station}")
        self._apply_timer_interval()
        if self.chkAutoStartSim.isChecked() and not self.sensor_timer.isActive():
            self.sensor_timer.start()
        elif not self.chkAutoStartSim.isChecked() and self.sensor_timer.isActive():
            self.sensor_timer.stop()
        QMessageBox.information(self, "Đã lưu cài đặt", "Đã lưu cài đặt hệ thống và áp dụng chu kỳ mới.")

    def _on_seed_sample_data(self) -> None:
        ans = QMessageBox.question(
            self, "Tạo dữ liệu mẫu 7 ngày",
            f"Tạo bộ dữ liệu mẫu 7 ngày mới cho cây '{self.active_crop['name']}'? (Dữ liệu cảm biến cũ sẽ được làm mới.)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            cnt = self.db.seed_sample_data(days=7, clear_existing=True)
            self._train_ml(show_status=False)
            self._refresh_overview_chart()
            self._refresh_history_chart()
            self._refresh_sensors_table()
            self._refresh_events_table()
            self._update_db_footer()
            QMessageBox.information(self, "Hoàn tất", f"Đã tạo {cnt} mẫu dữ liệu 7 ngày theo chu kỳ ngày–đêm.")

    def _on_backup_db(self) -> None:
        default_name = f"smartplant_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
        path, _ = QFileDialog.getSaveFileName(self, "Sao lưu SQLite", default_name, "SQLite DB (*.db)")
        if path:
            self.db.backup_to(path)
            QMessageBox.information(self, "Sao lưu thành công", f"Đã sao lưu cơ sở dữ liệu tại:\n{path}")

    def _on_restore_db(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Chọn tệp sao lưu SQLite", "", "SQLite DB (*.db)")
        if not path:
            return
        try:
            self.db.restore_from(path)
            self.active_crop = self.db.get_active_crop()
            self._populate_crop_combos(self.active_crop["id"])
            self._apply_crop_labels()
            self._train_ml(show_status=False)
            self._refresh_overview_chart()
            self._refresh_history_chart()
            self._refresh_events_table()
            self._refresh_sensors_table()
            self._update_db_footer()
            QMessageBox.information(self, "Khôi phục thành công", "Đã khôi phục dữ liệu từ bản sao lưu SQLite.")
        except Exception as exc:
            QMessageBox.critical(self, "Lỗi khôi phục", str(exc))

    def closeEvent(self, event) -> None:
        if self.sensor_timer.isActive():
            self.sensor_timer.stop()
        if self.api_timer.isActive():
            self.api_timer.stop()
        if self.weather_worker is not None and self.weather_worker.isRunning():
            self.weather_worker.quit()
            self.weather_worker.wait(1500)
        event.accept()
