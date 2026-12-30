"""
app/ml_engine.py — Machine Learning (scikit-learn):
1. DecisionTreeClassifier: Phân loại sức khỏe cây theo đặc trưng CHUẨN HÓA theo ngưỡng
   của loại cây đang chọn (đổi cây -> đánh giá thay đổi ngay).
2. LinearRegression: Hồi quy tuyến tính xu hướng độ ẩm đất & ước lượng giờ chạm ngưỡng tưới.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np
from sklearn.linear_model import LinearRegression
from sklearn.metrics import accuracy_score, mean_absolute_error
from sklearn.model_selection import train_test_split
from sklearn.tree import DecisionTreeClassifier

LABEL_NAMES = {
    0: "Khỏe mạnh",
    1: "Thiếu nước",
    2: "Quá ẩm",
    3: "Căng thẳng nhiệt",
    4: "Thiếu / dư sáng",
}

LABEL_LEVEL = {
    0: "ok",
    1: "warn",
    2: "warn",
    3: "danger",
    4: "warn",
}


def _normalize_features(
    soil: float,
    temp: float,
    light: float,
    air_hum: float,
    crop: dict[str, Any],
) -> tuple[float, float, float, float]:
    s_min = float(crop["soil_min"])
    s_max = float(crop["soil_max"])
    s_span = max(5.0, s_max - s_min)
    soil_norm = (soil - s_min) / s_span

    t_max = float(crop["temp_max"])
    temp_delta = temp - t_max

    l_min = float(crop["light_min"])
    l_max = float(crop["light_max"])
    l_span = max(1000.0, l_max - l_min)
    light_norm = (light - l_min) / l_span

    ah_mid = (float(crop.get("air_hum_min", 50.0)) + float(crop.get("air_hum_max", 80.0))) / 2.0
    hum_dev = (air_hum - ah_mid) / 30.0
    return soil_norm, temp_delta, light_norm, hum_dev


def _rule_label(soil_norm: float, temp_delta: float, light_norm: float) -> int:
    if temp_delta > 0.5:
        return 3
    if soil_norm < 0.0:
        return 1
    if soil_norm > 1.0:
        return 2
    if light_norm < -0.15 or light_norm > 1.25:
        return 4
    return 0


class PlantMLEngine:
    def __init__(self) -> None:
        self.clf = DecisionTreeClassifier(max_depth=6, random_state=42)
        self.reg = LinearRegression()
        self.is_trained = False
        self.accuracy: float | None = None
        self.mae: float | None = None
        self.n_samples: int = 0
        self.last_slope_per_hour: float = 0.0
        self.reg_curve_x: list[float] = []
        self.reg_curve_y: list[float] = []
        self.reg_pred_y: list[float] = []
        self.future_x: list[float] = []
        self.future_y: list[float] = []

    def _build_synthetic_training_set(self, n: int = 600) -> tuple[np.ndarray, np.ndarray]:
        rng = np.random.default_rng(24119214)
        soil_norm = rng.uniform(-0.6, 1.6, n)
        temp_delta = rng.uniform(-12.0, 6.0, n)
        light_norm = rng.uniform(-0.5, 1.7, n)
        hum_dev = rng.uniform(-1.0, 1.0, n)

        X = np.column_stack([soil_norm, temp_delta, light_norm, hum_dev])
        y = np.array([_rule_label(s, t, l) for s, t, l in zip(soil_norm, temp_delta, light_norm)])
        return X, y

    def train(self, readings: list[dict[str, Any]], crop: dict[str, Any]) -> dict[str, Any]:
        X_syn, y_syn = self._build_synthetic_training_set(600)
        real_X: list[list[float]] = []
        real_y: list[int] = []
        for r in readings[-300:]:
            feats = _normalize_features(
                float(r["soil_moisture"]), float(r["temperature"]),
                float(r["light_lux"]), float(r["air_humidity"]), crop,
            )
            real_X.append(list(feats))
            real_y.append(_rule_label(feats[0], feats[1], feats[2]))

        if real_X:
            X = np.vstack([X_syn, np.array(real_X)])
            y = np.concatenate([y_syn, np.array(real_y)])
        else:
            X, y = X_syn, y_syn

        X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.25, random_state=42, stratify=y)
        self.clf.fit(X_tr, y_tr)
        preds = self.clf.predict(X_te)
        self.accuracy = round(float(accuracy_score(y_te, preds)) * 100.0, 1)
        self.n_samples = int(len(X))

        recent = readings[-48:] if len(readings) >= 6 else []
        if len(recent) >= 6:
            try:
                t0 = datetime.strptime(recent[0]["timestamp"], "%Y-%m-%d %H:%M:%S")
                xs = np.array([
                    (datetime.strptime(r["timestamp"], "%Y-%m-%d %H:%M:%S") - t0).total_seconds() / 3600.0
                    for r in recent
                ]).reshape(-1, 1)
                ys = np.array([float(r["soil_moisture"]) for r in recent])
                if float(xs.max() - xs.min()) < 1e-4:
                    xs = np.arange(len(recent), dtype=float).reshape(-1, 1) * 0.1

                self.reg.fit(xs, ys)
                y_hat = self.reg.predict(xs)
                self.mae = round(float(mean_absolute_error(ys, y_hat)), 2)
                self.last_slope_per_hour = float(self.reg.coef_[0])

                x_now = float(xs[-1, 0])
                self.reg_curve_x = [round(float(v) - x_now, 2) for v in xs.ravel()]
                self.reg_curve_y = [round(float(v), 2) for v in ys]
                self.reg_pred_y = [round(float(v), 2) for v in y_hat]

                fx = np.linspace(x_now, x_now + 6.0, 13).reshape(-1, 1)
                fy = np.clip(self.reg.predict(fx), 0.0, 100.0)
                self.future_x = [round(float(v) - x_now, 2) for v in fx.ravel()]
                self.future_y = [round(float(v), 2) for v in fy]
            except Exception:
                self.mae = 0.0
                self.last_slope_per_hour = 0.0
        else:
            self.mae = 0.0
            self.last_slope_per_hour = -0.8

        self.is_trained = True
        return {
            "accuracy": self.accuracy,
            "mae": self.mae,
            "n_samples": self.n_samples,
            "slope_per_hour": round(self.last_slope_per_hour, 2),
        }

    def predict(
        self,
        soil: float,
        temp: float,
        light: float,
        air_hum: float,
        crop: dict[str, Any],
    ) -> dict[str, Any]:
        if not self.is_trained:
            self.train([], crop)

        s_norm, t_delta, l_norm, h_dev = _normalize_features(soil, temp, light, air_hum, crop)
        feats = np.array([[s_norm, t_delta, l_norm, h_dev]])
        cls_id = int(self.clf.predict(feats)[0])
        proba = self.clf.predict_proba(feats)[0]
        confidence = int(round(float(np.max(proba)) * 100.0))

        penalty = 0.0
        reasons: list[str] = []
        s_min, s_max = float(crop["soil_min"]), float(crop["soil_max"])
        t_max = float(crop["temp_max"])
        l_min, l_max = int(crop["light_min"]), int(crop["light_max"])

        if soil < s_min:
            penalty += min(45.0, (s_min - soil) * 2.2)
            reasons.append(f"Độ ẩm đất thấp ({soil:.1f}% < {s_min:.1f}%), cần tưới nước")
        elif soil > s_max:
            penalty += min(40.0, (soil - s_max) * 2.0)
            reasons.append(f"Độ ẩm đất vượt ngưỡng ({soil:.1f}% > {s_max:.1f}%), nguy cơ úng rễ")

        if temp > t_max:
            penalty += min(35.0, (temp - t_max) * 5.0)
            reasons.append(f"Nhiệt độ cao ({temp:.1f}°C > {t_max:.1f}°C)")

        if light < l_min:
            penalty += min(20.0, (l_min - light) / max(1000.0, l_min) * 25.0)
            reasons.append(f"Ánh sáng yếu ({light:,.0f} lx < {l_min:,.0f} lx)")
        elif light > l_max:
            penalty += min(20.0, (light - l_max) / max(1000.0, l_max) * 25.0)
            reasons.append(f"Ánh sáng gắt ({light:,.0f} lx > {l_max:,.0f} lx)")

        if not reasons:
            reasons.append(
                f"Các thông số đất, nhiệt độ và ánh sáng đều nằm trong vùng tối ưu của cây {crop['name']}."
            )

        health_score = int(round(max(10.0, min(100.0, 100.0 - penalty))))

        slope = self.last_slope_per_hour
        if soil <= s_min:
            eta_text = "Đã chạm ngưỡng — nên tưới ngay"
        elif slope < -0.15:
            hours_left = (soil - s_min) / abs(slope)
            eta_text = f"Còn ~{hours_left:.1f} giờ trước khi chạm ngưỡng tưới"
        elif slope > 0.15:
            eta_text = "Độ ẩm đất đang tăng (không cần tưới)"
        else:
            eta_text = "Độ ẩm đất đang ổn định"

        return {
            "class_id": cls_id,
            "label": LABEL_NAMES[cls_id],
            "level": LABEL_LEVEL[cls_id],
            "confidence": confidence,
            "health_score": health_score,
            "reasons": "; ".join(reasons),
            "slope_per_hour": round(slope, 2),
            "eta_text": eta_text,
            "accuracy": self.accuracy,
            "mae": self.mae,
            "n_samples": self.n_samples,
        }
