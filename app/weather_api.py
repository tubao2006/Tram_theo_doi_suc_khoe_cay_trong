"""
app/weather_api.py — Dịch vụ thời tiết Open-Meteo (không cần API key),
chạy nền trên QThread và tự chuyển sang cache SQLite khi mất mạng.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import requests

CITY_COORDS: dict[str, tuple[float, float]] = {
    "TP. Hồ Chí Minh": (10.8231, 106.6297),
    "Hà Nội": (21.0285, 105.8542),
    "Đà Lạt": (11.9404, 108.4583),
    "Đà Nẵng": (16.0544, 108.2022),
    "Cần Thơ": (10.0452, 105.7469),
    "Huế": (16.4637, 107.5909),
    "Nha Trang": (12.2388, 109.1967),
    "Hải Phòng": (20.8449, 106.6881),
}


def build_irrigation_advice(rain_prob: float, rain_threshold: int = 60, temp: float | None = None) -> str:
    parts: list[str] = []
    if rain_prob >= rain_threshold:
        parts.append(
            f"Dự báo khả năng mưa cao ({rain_prob:.0f}% ≥ {rain_threshold}%) — "
            "nên hoãn tưới tự động để tiết kiệm nước và tránh ngập úng."
        )
    elif rain_prob >= 40:
        parts.append(
            f"Có khả năng mưa rải rác ({rain_prob:.0f}%) — "
            "chỉ tưới lượng vừa đủ khi đất xuống dưới ngưỡng bật bơm."
        )
    else:
        parts.append(
            f"Ít khả năng mưa ({rain_prob:.0f}%) — "
            "cho phép chế độ AUTO tưới bình thường theo độ ẩm đất."
        )
    if temp is not None and temp >= 34.0:
        parts.append("Trời nóng, ưu tiên tưới sáng sớm hoặc chiều mát để giảm bay hơi.")
    return " ".join(parts)


def fetch_open_meteo(city: str, timeout: int = 8) -> dict[str, Any]:
    lat, lon = CITY_COORDS.get(city, CITY_COORDS["TP. Hồ Chí Minh"])
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": lat,
        "longitude": lon,
        "current": "temperature_2m,relative_humidity_2m,wind_speed_10m",
        "hourly": "precipitation_probability,temperature_2m",
        "forecast_days": 2,
        "timezone": "Asia/Ho_Chi_Minh",
    }
    resp = requests.get(url, params=params, timeout=timeout)
    resp.raise_for_status()
    payload = resp.json()

    current = payload.get("current", {})
    hourly = payload.get("hourly", {})
    times = hourly.get("time", [])
    probs = hourly.get("precipitation_probability", [])

    now_iso = datetime.now().strftime("%Y-%m-%dT%H:00")
    start_idx = 0
    for idx, t in enumerate(times):
        if t >= now_iso:
            start_idx = idx
            break
    slice_times = times[start_idx:start_idx + 24]
    slice_probs = probs[start_idx:start_idx + 24]
    hourly_pairs = [
        {"hour": t[-5:], "rain_prob": float(p if p is not None else 0)}
        for t, p in zip(slice_times, slice_probs)
    ]
    rain_prob_24h = max((p["rain_prob"] for p in hourly_pairs), default=0.0)

    return {
        "city": city,
        "temperature": round(float(current.get("temperature_2m", 0.0)), 1),
        "humidity": round(float(current.get("relative_humidity_2m", 0.0)), 1),
        "wind_speed": round(float(current.get("wind_speed_10m", 0.0)), 1),
        "rain_prob_24h": round(rain_prob_24h, 0),
        "hourly_json": json.dumps(hourly_pairs, ensure_ascii=False),
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "from_cache": False,
    }


def parse_hourly_pairs(hourly_json: str | None) -> list[dict[str, Any]]:
    if not hourly_json:
        return []
    try:
        data = json.loads(hourly_json)
        if isinstance(data, list):
            return data
    except (json.JSONDecodeError, TypeError):
        pass
    return []


try:
    from PyQt6.QtCore import QThread, pyqtSignal

    class WeatherWorker(QThread):
        weather_ready = pyqtSignal(dict)
        weather_error = pyqtSignal(str, str)

        def __init__(self, city: str, parent=None) -> None:
            super().__init__(parent)
            self.city = city

        def run(self) -> None:
            try:
                data = fetch_open_meteo(self.city)
                self.weather_ready.emit(data)
            except Exception as exc:
                self.weather_error.emit(self.city, str(exc))
except ImportError:
    WeatherWorker = None  # type: ignore[assignment,misc]
