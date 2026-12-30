"""
app/simulator.py — Bộ mô phỏng vật lý cảm biến nhà kính.
Độ ẩm đất tăng khi bơm bật, giảm dần do bay hơi phụ thuộc nhiệt độ & ánh sáng.
Hỗ trợ chế độ ghi đè trực tiếp bằng thanh trượt để kiểm thử & bảo vệ đồ án.
"""
from __future__ import annotations

import math
import random
from datetime import datetime
from typing import Any


class SensorSimulator:
    def __init__(self, initial: dict[str, Any] | None = None) -> None:
        if initial:
            self.soil = float(initial.get("soil_moisture", 42.5))
            self.temp = float(initial.get("temperature", 29.4))
            self.light = int(initial.get("light_lux", 18500))
            self.air_hum = float(initial.get("air_humidity", 68.0))
        else:
            self.soil = 42.5
            self.temp = 29.4
            self.light = 18500
            self.air_hum = 68.0

        self.manual_override = False
        self._manual_values = {
            "soil_moisture": self.soil,
            "temperature": self.temp,
            "light_lux": self.light,
            "air_humidity": self.air_hum,
        }

    def set_manual_override(self, enabled: bool) -> None:
        self.manual_override = bool(enabled)

    def set_manual_values(self, soil: float, temp: float, light: int, air_hum: float) -> None:
        self._manual_values = {
            "soil_moisture": max(0.0, min(100.0, float(soil))),
            "temperature": max(10.0, min(50.0, float(temp))),
            "light_lux": max(0, min(100000, int(light))),
            "air_humidity": max(10.0, min(100.0, float(air_hum))),
        }
        if self.manual_override:
            self.soil = self._manual_values["soil_moisture"]
            self.temp = self._manual_values["temperature"]
            self.light = self._manual_values["light_lux"]
            self.air_hum = self._manual_values["air_humidity"]

    def step(
        self,
        pump_on: bool,
        outdoor_temp: float | None = None,
        outdoor_hum: float | None = None,
    ) -> dict[str, Any]:
        if self.manual_override:
            return {
                "soil_moisture": round(self._manual_values["soil_moisture"], 1),
                "temperature": round(self._manual_values["temperature"], 1),
                "light_lux": int(self._manual_values["light_lux"]),
                "air_humidity": round(self._manual_values["air_humidity"], 1),
                "pump_state": 1 if pump_on else 0,
                "source": "Giả lập tay",
            }

        now = datetime.now()
        hour = now.hour + now.minute / 60.0
        day_phase = math.sin((hour - 6.0) / 12.0 * math.pi)

        if 6.0 <= hour <= 18.0:
            target_light = 22000 * max(0.25, day_phase) + 6000
        else:
            target_light = 16500
        self.light = int(max(0, min(60000, self.light * 0.65 + target_light * 0.35 + random.gauss(0, 750))))

        target_temp = outdoor_temp if outdoor_temp is not None else (27.5 + 4.0 * max(0.0, day_phase))
        self.temp = max(15.0, min(46.0, self.temp * 0.78 + target_temp * 0.22 + random.gauss(0, 0.28)))

        target_hum = outdoor_hum if outdoor_hum is not None else (74.0 - (self.temp - 25.0) * 1.6)
        self.air_hum = max(25.0, min(95.0, self.air_hum * 0.8 + target_hum * 0.2 + random.gauss(0, 0.9)))

        if pump_on:
            gain = random.uniform(2.6, 4.2)
            self.soil = min(96.0, self.soil + gain)
        else:
            evap = 0.28 + max(0.0, (self.temp - 24.0) * 0.04) + (self.light / 50000.0) * 0.32
            loss = evap + random.uniform(0.05, 0.35)
            self.soil = max(5.0, self.soil - loss)

        return {
            "soil_moisture": round(self.soil, 1),
            "temperature": round(self.temp, 1),
            "light_lux": int(self.light),
            "air_humidity": round(self.air_hum, 1),
            "pump_state": 1 if pump_on else 0,
            "source": "Mô phỏng",
        }
