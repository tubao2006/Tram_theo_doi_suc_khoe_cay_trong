"""
app/database.py — Quản lý cơ sở dữ liệu SQLite cho SmartPlant Monitor.
5 bảng: crop_profiles, sensor_readings, event_logs, settings, weather_cache.
"""
from __future__ import annotations

import math
import random
import shutil
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

# Danh sách 10 hồ sơ cây trồng mặc định (giữ nguyên theo duyệt)
DEFAULT_CROP_PROFILES: list[dict[str, Any]] = [
    {"name": "Cà chua", "soil_min": 35.0, "soil_max": 65.0, "temp_max": 34.0, "light_min": 10000, "light_max": 45000, "air_hum_min": 50.0, "air_hum_max": 80.0, "note": "Cây ăn quả ưa nắng, tránh úng rễ."},
    {"name": "Xà lách", "soil_min": 50.0, "soil_max": 75.0, "temp_max": 26.0, "light_min": 6000, "light_max": 25000, "air_hum_min": 60.0, "air_hum_max": 85.0, "note": "Rau ăn lá ưa ẩm mát, nhạy cảm với nắng gắt."},
    {"name": "Hoa lan", "soil_min": 30.0, "soil_max": 55.0, "temp_max": 30.0, "light_min": 5000, "light_max": 20000, "air_hum_min": 55.0, "air_hum_max": 80.0, "note": "Ưa ẩm thoáng, ánh sáng khuếch tán nhẹ."},
    {"name": "Dâu tây", "soil_min": 45.0, "soil_max": 70.0, "temp_max": 25.0, "light_min": 12000, "light_max": 35000, "air_hum_min": 55.0, "air_hum_max": 75.0, "note": "Ưa khí hậu mát mẻ, độ ẩm đất ổn định."},
    {"name": "Ớt chuông", "soil_min": 40.0, "soil_max": 65.0, "temp_max": 32.0, "light_min": 12000, "light_max": 40000, "air_hum_min": 50.0, "air_hum_max": 75.0, "note": "Cần nhiều ánh sáng để đậu trái tốt."},
    {"name": "Dưa leo", "soil_min": 45.0, "soil_max": 72.0, "temp_max": 33.0, "light_min": 10000, "light_max": 40000, "air_hum_min": 55.0, "air_hum_max": 80.0, "note": "Nhu cầu nước cao trong giai đoạn ra quả."},
    {"name": "Rau muống", "soil_min": 60.0, "soil_max": 85.0, "temp_max": 35.0, "light_min": 12000, "light_max": 45000, "air_hum_min": 60.0, "air_hum_max": 90.0, "note": "Rất ưa nước, chịu nhiệt tốt."},
    {"name": "Trầu bà (Nội thất)", "soil_min": 35.0, "soil_max": 60.0, "temp_max": 31.0, "light_min": 1000, "light_max": 10000, "air_hum_min": 50.0, "air_hum_max": 75.0, "note": "Cây nội thất ưa bóng râm, tưới vừa phải."},
    {"name": "Sen đá / Xương rồng", "soil_min": 12.0, "soil_max": 30.0, "temp_max": 38.0, "light_min": 15000, "light_max": 55000, "air_hum_min": 25.0, "air_hum_max": 55.0, "note": "Chịu hạn tốt, rất dễ úng nếu tưới nhiều."},
    {"name": "Húng quế / Bạc hà", "soil_min": 45.0, "soil_max": 70.0, "temp_max": 30.0, "light_min": 8000, "light_max": 30000, "air_hum_min": 55.0, "air_hum_max": 80.0, "note": "Rau gia vị ưa đất ẩm tơi xốp và nắng vừa."},
]

DEFAULT_SETTINGS: dict[str, str] = {
    "station_name": "Nhà kính số 1",
    "sample_interval_sec": "3",
    "auto_start_sim": "1",
    "use_realtime_api": "1",
    "city": "TP. Hồ Chí Minh",
    "pump_mode": "AUTO",
    "delay_on_rain": "1",
    "rain_threshold": "60",
    "enable_timeout": "1",
    "pump_timeout_sec": "120",
    "enable_schedule": "0",
    "schedule_time": "06:30",
    "schedule_duration_sec": "20",
}

FMT_DT = "%Y-%m-%d %H:%M:%S"


class DatabaseManager:
    """Lớp truy xuất và bảo trì SQLite data/smartplant.db."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    def init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS crop_profiles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    soil_min REAL NOT NULL,
                    soil_max REAL NOT NULL,
                    temp_max REAL NOT NULL,
                    light_min INTEGER NOT NULL,
                    light_max INTEGER NOT NULL,
                    air_hum_min REAL NOT NULL DEFAULT 50.0,
                    air_hum_max REAL NOT NULL DEFAULT 80.0,
                    note TEXT DEFAULT '',
                    is_default INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sensor_readings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    soil_moisture REAL NOT NULL,
                    temperature REAL NOT NULL,
                    light_lux INTEGER NOT NULL,
                    air_humidity REAL NOT NULL,
                    pump_state INTEGER NOT NULL DEFAULT 0,
                    source TEXT NOT NULL DEFAULT 'Mô phỏng',
                    crop_name TEXT DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_readings_ts ON sensor_readings(timestamp);

                CREATE TABLE IF NOT EXISTS event_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    level TEXT NOT NULL,
                    category TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    message TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_events_ts ON event_logs(timestamp);

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS weather_cache (
                    city TEXT PRIMARY KEY,
                    temperature REAL,
                    humidity REAL,
                    wind_speed REAL,
                    rain_prob_24h REAL,
                    hourly_json TEXT,
                    updated_at TEXT NOT NULL
                );
                """
            )
            now_str = datetime.now().strftime(FMT_DT)
            for crop in DEFAULT_CROP_PROFILES:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO crop_profiles
                    (name, soil_min, soil_max, temp_max, light_min, light_max,
                     air_hum_min, air_hum_max, note, is_default, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                    """,
                    (
                        crop["name"], crop["soil_min"], crop["soil_max"], crop["temp_max"],
                        crop["light_min"], crop["light_max"], crop["air_hum_min"],
                        crop["air_hum_max"], crop["note"], now_str,
                    ),
                )
            for k, v in DEFAULT_SETTINGS.items():
                conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))
            cur = conn.execute("SELECT value FROM settings WHERE key='active_crop_id'").fetchone()
            if cur is None:
                row = conn.execute("SELECT id FROM crop_profiles ORDER BY id ASC LIMIT 1").fetchone()
                if row:
                    conn.execute(
                        "INSERT INTO settings (key, value) VALUES ('active_crop_id', ?)",
                        (str(row["id"]),),
                    )
            conn.commit()

        if self.count_readings() == 0:
            self.seed_sample_data(days=7, clear_existing=False)
            self.add_event(
                "INFO", "Hệ thống", "AUTO",
                "Khởi tạo SQLite lần đầu (10 hồ sơ cây trồng & dữ liệu mẫu 7 ngày).",
            )

    # ---------------- SETTINGS ----------------
    def get_setting(self, key: str, default: str = "") -> str:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            return row["value"] if row else default

    def set_setting(self, key: str, value: Any) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)),
            )
            conn.commit()

    def get_all_settings(self) -> dict[str, str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
            return {r["key"]: r["value"] for r in rows}

    # ---------------- CROP PROFILES CRUD ----------------
    def get_crops(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM crop_profiles ORDER BY is_default DESC, id ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_crop_by_id(self, crop_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM crop_profiles WHERE id=?", (crop_id,)).fetchone()
            return dict(row) if row else None

    def get_crop_by_name(self, name: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM crop_profiles WHERE name=?", (name,)).fetchone()
            return dict(row) if row else None

    def get_active_crop(self) -> dict[str, Any]:
        cid = self.get_setting("active_crop_id", "1")
        try:
            crop = self.get_crop_by_id(int(cid))
            if crop:
                return crop
        except ValueError:
            pass
        return self.get_crops()[0]

    def set_active_crop(self, crop_id: int) -> None:
        self.set_setting("active_crop_id", str(crop_id))

    def add_crop(
        self,
        name: str,
        soil_min: float,
        soil_max: float,
        temp_max: float,
        light_min: int,
        light_max: int,
        air_hum_min: float = 50.0,
        air_hum_max: float = 80.0,
        note: str = "",
    ) -> int:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Tên cây trồng không được để trống.")
        if soil_min >= soil_max:
            raise ValueError("Ngưỡng bật bơm phải nhỏ hơn ngưỡng tắt bơm.")
        if light_min >= light_max:
            raise ValueError("Ánh sáng tối thiểu phải nhỏ hơn ánh sáng tối đa.")
        now_str = datetime.now().strftime(FMT_DT)
        with self._connect() as conn:
            try:
                cur = conn.execute(
                    """
                    INSERT INTO crop_profiles
                    (name, soil_min, soil_max, temp_max, light_min, light_max,
                     air_hum_min, air_hum_max, note, is_default, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (
                        clean_name, float(soil_min), float(soil_max), float(temp_max),
                        int(light_min), int(light_max), float(air_hum_min), float(air_hum_max),
                        note.strip(), now_str,
                    ),
                )
                conn.commit()
                return int(cur.lastrowid)
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"Cây trồng '{clean_name}' đã tồn tại trong cơ sở dữ liệu.") from exc

    def update_crop(
        self,
        crop_id: int,
        name: str | None = None,
        soil_min: float | None = None,
        soil_max: float | None = None,
        temp_max: float | None = None,
        light_min: int | None = None,
        light_max: int | None = None,
        air_hum_min: float | None = None,
        air_hum_max: float | None = None,
        note: str | None = None,
    ) -> None:
        current = self.get_crop_by_id(crop_id)
        if not current:
            raise ValueError("Không tìm thấy hồ sơ cây trồng.")
        new_name = (name if name is not None else current["name"]).strip()
        s_min = float(soil_min if soil_min is not None else current["soil_min"])
        s_max = float(soil_max if soil_max is not None else current["soil_max"])
        t_max = float(temp_max if temp_max is not None else current["temp_max"])
        l_min = int(light_min if light_min is not None else current["light_min"])
        l_max = int(light_max if light_max is not None else current["light_max"])
        ah_min = float(air_hum_min if air_hum_min is not None else current["air_hum_min"])
        ah_max = float(air_hum_max if air_hum_max is not None else current["air_hum_max"])
        new_note = (note if note is not None else (current["note"] or "")).strip()
        if not new_name:
            raise ValueError("Tên cây trồng không được để trống.")
        if s_min >= s_max:
            raise ValueError("Ngưỡng bật bơm phải nhỏ hơn ngưỡng tắt bơm.")
        if l_min >= l_max:
            raise ValueError("Ánh sáng tối thiểu phải nhỏ hơn ánh sáng tối đa.")
        with self._connect() as conn:
            try:
                conn.execute(
                    """
                    UPDATE crop_profiles
                    SET name=?, soil_min=?, soil_max=?, temp_max=?,
                        light_min=?, light_max=?, air_hum_min=?, air_hum_max=?, note=?
                    WHERE id=?
                    """,
                    (new_name, s_min, s_max, t_max, l_min, l_max, ah_min, ah_max, new_note, crop_id),
                )
                conn.commit()
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"Tên '{new_name}' bị trùng với một hồ sơ cây khác.") from exc

    def reset_default_crop(self, crop_id: int) -> bool:
        crop = self.get_crop_by_id(crop_id)
        if not crop:
            return False
        for d in DEFAULT_CROP_PROFILES:
            if d["name"] == crop["name"]:
                self.update_crop(
                    crop_id,
                    soil_min=d["soil_min"],
                    soil_max=d["soil_max"],
                    temp_max=d["temp_max"],
                    light_min=d["light_min"],
                    light_max=d["light_max"],
                    air_hum_min=d["air_hum_min"],
                    air_hum_max=d["air_hum_max"],
                    note=d["note"],
                )
                return True
        return False

    def delete_crop(self, crop_id: int) -> None:
        crop = self.get_crop_by_id(crop_id)
        if not crop:
            raise ValueError("Không tìm thấy hồ sơ cây trồng.")
        if crop["is_default"]:
            raise ValueError("Không thể xóa hồ sơ cây trồng mặc định của hệ thống.")
        all_crops = self.get_crops()
        if len(all_crops) <= 1:
            raise ValueError("Cần giữ lại ít nhất 1 hồ sơ cây trồng.")
        with self._connect() as conn:
            conn.execute("DELETE FROM crop_profiles WHERE id=?", (crop_id,))
            conn.commit()
        if self.get_setting("active_crop_id") == str(crop_id):
            fallback = next((c for c in self.get_crops() if c["id"] != crop_id), None)
            if fallback:
                self.set_active_crop(fallback["id"])

    # ---------------- SENSOR READINGS ----------------
    def add_reading(
        self,
        soil_moisture: float,
        temperature: float,
        light_lux: int,
        air_humidity: float,
        pump_state: bool | int = False,
        source: str = "Mô phỏng",
        crop_name: str = "",
        timestamp: str | None = None,
    ) -> int:
        ts = timestamp or datetime.now().strftime(FMT_DT)
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO sensor_readings
                (timestamp, soil_moisture, temperature, light_lux, air_humidity, pump_state, source, crop_name)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ts,
                    round(float(soil_moisture), 1),
                    round(float(temperature), 1),
                    int(round(light_lux)),
                    round(float(air_humidity), 1),
                    1 if pump_state else 0,
                    source,
                    crop_name,
                ),
            )
            conn.commit()
            return int(cur.lastrowid)

    def get_readings(
        self,
        start_dt: str | None = None,
        end_dt: str | None = None,
        source: str | None = None,
        limit: int | None = None,
        ascending: bool = True,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if start_dt:
            clauses.append("timestamp >= ?")
            params.append(start_dt)
        if end_dt:
            clauses.append("timestamp <= ?")
            params.append(end_dt)
        if source and source != "Tất cả nguồn":
            clauses.append("source = ?")
            params.append(source)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        order = "ASC" if ascending else "DESC"
        lim_sql = f"LIMIT {int(limit)}" if (limit and limit > 0) else ""
        sql = f"SELECT * FROM sensor_readings {where} ORDER BY timestamp {order}, id {order} {lim_sql}"
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def get_latest_reading(self) -> dict[str, Any] | None:
        rows = self.get_readings(limit=1, ascending=False)
        return rows[0] if rows else None

    def delete_reading(self, reading_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM sensor_readings WHERE id=?", (reading_id,))
            conn.commit()

    def count_readings(self) -> int:
        with self._connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM sensor_readings").fetchone()[0])

    # ---------------- EVENT LOGS ----------------
    def add_event(
        self,
        level: str,
        category: str,
        mode: str,
        message: str,
        timestamp: str | None = None,
    ) -> int:
        ts = timestamp or datetime.now().strftime(FMT_DT)
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO event_logs (timestamp, level, category, mode, message)
                VALUES (?, ?, ?, ?, ?)
                """,
                (ts, level.upper(), category, mode, message),
            )
            conn.commit()
            return int(cur.lastrowid)

    def get_events(
        self,
        level: str | None = None,
        keyword: str | None = None,
        start_dt: str | None = None,
        end_dt: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if level and level != "Tất cả mức":
            clauses.append("level = ?")
            params.append(level.upper())
        if keyword:
            clauses.append("(message LIKE ? OR category LIKE ? OR mode LIKE ?)")
            like = f"%{keyword.strip()}%"
            params.extend([like, like, like])
        if start_dt:
            clauses.append("timestamp >= ?")
            params.append(start_dt)
        if end_dt:
            clauses.append("timestamp <= ?")
            params.append(end_dt)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM event_logs {where} ORDER BY timestamp DESC, id DESC LIMIT ?"
        params.append(int(limit))
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def clear_old_events(self, keep_days: int = 7) -> int:
        cutoff = (datetime.now() - timedelta(days=keep_days)).strftime(FMT_DT)
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM event_logs WHERE timestamp < ?", (cutoff,))
            if cur.rowcount == 0:
                cur = conn.execute(
                    "DELETE FROM event_logs WHERE id NOT IN "
                    "(SELECT id FROM event_logs ORDER BY id DESC LIMIT 30)"
                )
            conn.commit()
            return int(cur.rowcount)

    def count_events(self) -> int:
        with self._connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM event_logs").fetchone()[0])

    # ---------------- WEATHER CACHE ----------------
    def save_weather_cache(self, data: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO weather_cache
                (city, temperature, humidity, wind_speed, rain_prob_24h, hourly_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(city) DO UPDATE SET
                    temperature=excluded.temperature,
                    humidity=excluded.humidity,
                    wind_speed=excluded.wind_speed,
                    rain_prob_24h=excluded.rain_prob_24h,
                    hourly_json=excluded.hourly_json,
                    updated_at=excluded.updated_at
                """,
                (
                    data["city"],
                    data.get("temperature"),
                    data.get("humidity"),
                    data.get("wind_speed"),
                    data.get("rain_prob_24h"),
                    data.get("hourly_json", "[]"),
                    data.get("updated_at", datetime.now().strftime(FMT_DT)),
                ),
            )
            conn.commit()

    def get_weather_cache(self, city: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM weather_cache WHERE city=?", (city,)).fetchone()
            return dict(row) if row else None

    # ---------------- SEED & BACKUP ----------------
    def seed_sample_data(self, days: int = 7, clear_existing: bool = False) -> int:
        crop = self.get_active_crop()
        s_min = float(crop["soil_min"])
        s_max = float(crop["soil_max"])
        t_max = float(crop["temp_max"])
        rng = random.Random(24119214 + int(datetime.now().timestamp()) % 1000)

        now = datetime.now().replace(minute=0, second=0, microsecond=0)
        start = now - timedelta(days=days)
        step_minutes = 30
        total_steps = int((days * 24 * 60) / step_minutes)

        soil = (s_min + s_max) / 2.0 + 6.0
        pump_on = False
        readings_batch: list[tuple] = []
        events_batch: list[tuple] = []

        for i in range(total_steps + 1):
            ts_dt = start + timedelta(minutes=i * step_minutes)
            if ts_dt > datetime.now():
                break
            ts_str = ts_dt.strftime(FMT_DT)
            hour = ts_dt.hour + ts_dt.minute / 60.0

            day_phase = math.sin((hour - 6.0) / 12.0 * math.pi)
            if 5.5 <= hour <= 18.5:
                light = max(800, int(36000 * max(0.0, day_phase) + rng.gauss(0, 1800)))
            else:
                light = max(50, int(rng.uniform(80, 420)))

            base_temp = 24.5 + 8.5 * max(0.0, day_phase) + rng.gauss(0, 0.7)
            temp = round(max(18.0, min(42.0, base_temp)), 1)
            air_hum = round(max(35.0, min(95.0, 82.0 - (temp - 24.0) * 2.1 + rng.gauss(0, 2.5))), 1)

            evap = 0.45 + max(0.0, (temp - 24.0) * 0.08) + (light / 45000.0) * 0.55
            if pump_on:
                soil += rng.uniform(5.2, 7.6)
                if soil >= s_max:
                    soil = min(96.0, soil)
                    pump_on = False
                    events_batch.append((
                        ts_str, "INFO", "Máy bơm", "AUTO",
                        f"Tự động TẮT bơm (độ ẩm đất đạt {soil:.1f}% > ngưỡng {s_max:.1f}%)."
                    ))
            else:
                soil -= evap + rng.uniform(0.1, 0.55)
                if soil <= s_min:
                    soil = max(8.0, soil)
                    pump_on = True
                    events_batch.append((
                        ts_str, "WARNING", "Máy bơm", "AUTO",
                        f"Đất khô ({soil:.1f}% < {s_min:.1f}%) — Tự động BẬT bơm tưới."
                    ))

            if temp > t_max and i % 4 == 0:
                events_batch.append((
                    ts_str, "WARNING", "Nhiệt độ", "AUTO",
                    f"Nhiệt độ cao {temp:.1f}°C vượt ngưỡng {t_max:.1f}°C của cây {crop['name']}."
                ))

            soil = max(5.0, min(95.0, soil))
            readings_batch.append((
                ts_str, round(soil, 1), temp, light, air_hum,
                1 if pump_on else 0, "Dữ liệu mẫu", crop["name"],
            ))

        with self._connect() as conn:
            if clear_existing:
                conn.execute("DELETE FROM sensor_readings")
            conn.executemany(
                """
                INSERT INTO sensor_readings
                (timestamp, soil_moisture, temperature, light_lux, air_humidity, pump_state, source, crop_name)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                readings_batch,
            )
            if events_batch:
                conn.executemany(
                    """
                    INSERT INTO event_logs (timestamp, level, category, mode, message)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    events_batch[-60:],
                )
            conn.commit()
        return len(readings_batch)

    def get_stats(self) -> dict[str, Any]:
        size_kb = self.db_path.stat().st_size / 1024.0 if self.db_path.exists() else 0.0
        return {
            "readings": self.count_readings(),
            "events": self.count_events(),
            "crops": len(self.get_crops()),
            "size_kb": round(size_kb, 1),
            "path": str(self.db_path),
        }

    def backup_to(self, dest_path: str | Path) -> None:
        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as src_conn:
            with sqlite3.connect(str(dest)) as dst_conn:
                src_conn.backup(dst_conn)

    def restore_from(self, src_path: str | Path) -> None:
        src = Path(src_path)
        if not src.exists():
            raise FileNotFoundError(f"Không tìm thấy tệp sao lưu: {src}")
        test_conn = sqlite3.connect(str(src))
        try:
            tables = {r[0] for r in test_conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "sensor_readings" not in tables:
                raise ValueError("Tệp SQLite không đúng cấu trúc của SmartPlant Monitor.")
        finally:
            test_conn.close()
        shutil.copy2(str(src), str(self.db_path))
        self.init_db()
