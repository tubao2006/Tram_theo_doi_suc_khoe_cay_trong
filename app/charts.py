"""
app/charts.py — Nhúng biểu đồ matplotlib (QtAgg) nền sáng doanh nghiệp, hỗ trợ Unicode tiếng Việt.
4 vùng nhúng:
  1. OverviewMoistureChart (Trang 01)
  2. HistoryMainChart + NavigationToolbar2QT (Trang 03)
  3. WeatherRainChart (Trang 05 trái)
  4. MlTrendChart (Trang 05 phải)
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.rcParams["axes.unicode_minus"] = False
matplotlib.rcParams["font.family"] = ["DejaVu Sans", "Segoe UI", "Arial", "sans-serif"]

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.dates import DateFormatter, AutoDateLocator
from matplotlib.figure import Figure
from PyQt6.QtWidgets import QVBoxLayout, QWidget


def _parse_ts(ts_list: list[str]) -> list[datetime]:
    out: list[datetime] = []
    for ts in ts_list:
        try:
            out.append(datetime.strptime(ts, "%Y-%m-%d %H:%M:%S"))
        except Exception:
            out.append(datetime.now())
    return out


def _style_axes(ax) -> None:
    ax.set_facecolor("#FFFFFF")
    ax.grid(True, linestyle="--", linewidth=0.6, color="#CBD5E1", alpha=0.8)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#94A3B8")
    ax.spines["bottom"].set_color("#94A3B8")
    ax.tick_params(colors="#334155", labelsize=8)


class BaseChartWidget(QWidget):
    def __init__(self, width: float = 5.4, height: float = 2.8, dpi: int = 100, with_toolbar: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.figure = Figure(figsize=(width, height), dpi=dpi, facecolor="#FFFFFF")
        self.canvas = FigureCanvasQTAgg(self.figure)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        if with_toolbar:
            self.toolbar = NavigationToolbar2QT(self.canvas, self)
            self.toolbar.setStyleSheet("background-color:#F8FAFC; border:none; border-bottom:1px solid #CBD5E1;")
            layout.addWidget(self.toolbar)
        else:
            self.toolbar = None
        layout.addWidget(self.canvas)

    def save_png(self, filepath: str | Path, dpi: int = 150) -> None:
        self.figure.savefig(str(filepath), dpi=dpi, facecolor="#FFFFFF", bbox_inches="tight")


class OverviewMoistureChart(BaseChartWidget):
    """Biểu đồ độ ẩm đất 24h gần nhất + vùng an toàn Min–Max."""
    def __init__(self, parent=None) -> None:
        super().__init__(width=5.8, height=2.4, dpi=100, with_toolbar=False, parent=parent)

    def update_data(self, readings: list[dict[str, Any]], crop: dict[str, Any]) -> None:
        self.figure.clear()
        ax = self.figure.add_subplot(111)
        _style_axes(ax)

        s_min = float(crop["soil_min"])
        s_max = float(crop["soil_max"])
        ax.axhspan(s_min, s_max, color="#DCFCE7", alpha=0.55, label=f"Vùng an toàn ({s_min:.0f}–{s_max:.0f}%)")
        ax.axhline(s_min, color="#DC2626", linestyle="--", linewidth=1.0, label=f"Bật bơm ({s_min:.0f}%)")
        ax.axhline(s_max, color="#1D4ED8", linestyle="--", linewidth=1.0, label=f"Tắt bơm ({s_max:.0f}%)")

        if readings:
            xs = _parse_ts([r["timestamp"] for r in readings])
            ys = [float(r["soil_moisture"]) for r in readings]
            ax.plot(xs, ys, color="#1F6F4A", linewidth=1.9, label="Độ ẩm đất (%)")
            # Đánh dấu điểm bơm bật
            px = [x for x, r in zip(xs, readings) if r.get("pump_state")]
            py = [y for y, r in zip(ys, readings) if r.get("pump_state")]
            if px:
                ax.scatter(px, py, color="#0284C7", s=16, zorder=5, label="Bơm đang bật")
            ax.xaxis.set_major_locator(AutoDateLocator(minticks=4, maxticks=8))
            ax.xaxis.set_major_formatter(DateFormatter("%H:%M"))
            ax.set_ylim(0, 100)
            ax.set_ylabel("Độ ẩm (%)", fontsize=8, color="#334155")
            ax.set_title(f"Độ ẩm đất 24h — {crop['name']}", fontsize=9, fontweight="bold", color="#0F172A", pad=6)
            ax.legend(loc="upper left", fontsize=7, frameon=True, facecolor="#FFFFFF", edgecolor="#CBD5E1", ncol=2)
        else:
            ax.text(0.5, 0.5, "Chưa có dữ liệu trong 24 giờ qua", ha="center", va="center", color="#64748B", transform=ax.transAxes)

        self.figure.tight_layout(pad=1.0)
        self.canvas.draw_idle()


class HistoryMainChart(BaseChartWidget):
    """Biểu đồ lịch sử đầy đủ Trang 03 kèm Zoom/Pan Toolbar."""
    def __init__(self, parent=None) -> None:
        super().__init__(width=8.2, height=4.0, dpi=100, with_toolbar=True, parent=parent)

    def update_data(self, readings: list[dict[str, Any]], metric: str, crop: dict[str, Any]) -> None:
        self.figure.clear()
        if not readings:
            ax = self.figure.add_subplot(111)
            ax.text(0.5, 0.5, "Không có dữ liệu trong khoảng thời gian đã chọn", ha="center", va="center", color="#64748B", fontsize=10)
            ax.axis("off")
            self.canvas.draw_idle()
            return

        xs = _parse_ts([r["timestamp"] for r in readings])
        span_hours = (xs[-1] - xs[0]).total_seconds() / 3600.0 if len(xs) > 1 else 1.0
        date_fmt = "%H:%M" if span_hours <= 30 else "%d/%m %H:%M"

        if metric == "Tổng hợp 4 thông số":
            axes = self.figure.subplots(2, 2, sharex=True)
            cfg = [
                (axes[0, 0], "soil_moisture", "Độ ẩm đất (%)", "#1F6F4A", (float(crop["soil_min"]), float(crop["soil_max"]))),
                (axes[0, 1], "temperature", "Nhiệt độ (°C)", "#B45309", (None, float(crop["temp_max"]))),
                (axes[1, 0], "light_lux", "Ánh sáng (lux)", "#1D4ED8", (int(crop["light_min"]), int(crop["light_max"]))),
                (axes[1, 1], "air_humidity", "Độ ẩm không khí (%)", "#0E7490", (None, None)),
            ]
            for ax, key, title, color, bounds in cfg:
                _style_axes(ax)
                ys = [float(r[key]) for r in readings]
                if bounds[0] is not None and bounds[1] is not None:
                    ax.axhspan(bounds[0], bounds[1], color="#DCFCE7", alpha=0.45)
                elif bounds[1] is not None:
                    ax.axhline(bounds[1], color="#DC2626", linestyle="--", linewidth=0.9, label=f"Max {bounds[1]:.0f}")
                ax.plot(xs, ys, color=color, linewidth=1.6)
                ax.set_title(title, fontsize=9, fontweight="bold", color="#0F172A", pad=4)
                ax.xaxis.set_major_locator(AutoDateLocator(minticks=3, maxticks=6))
                ax.xaxis.set_major_formatter(DateFormatter(date_fmt))
            self.figure.suptitle(f"Tổng hợp 4 thông số — {crop['name']}", fontsize=10, fontweight="bold", color="#0F172A")
            self.figure.tight_layout(rect=[0, 0, 1, 0.96])
            self.canvas.draw_idle()
            return

        ax = self.figure.add_subplot(111)
        _style_axes(ax)
        if metric == "Độ ẩm đất (%)":
            ys = [float(r["soil_moisture"]) for r in readings]
            s_min, s_max = float(crop["soil_min"]), float(crop["soil_max"])
            ax.axhspan(s_min, s_max, color="#DCFCE7", alpha=0.5, label=f"Vùng an toàn ({s_min:.0f}–{s_max:.0f}%)")
            ax.axhline(s_min, color="#DC2626", linestyle="--", linewidth=1.1, label=f"Ngưỡng bật ({s_min:.0f}%)")
            ax.axhline(s_max, color="#1D4ED8", linestyle="--", linewidth=1.1, label=f"Ngưỡng tắt ({s_max:.0f}%)")
            ax.plot(xs, ys, color="#1F6F4A", linewidth=2.0, label="Độ ẩm đất (%)")
            px = [x for x, r in zip(xs, readings) if r.get("pump_state")]
            py = [y for y, r in zip(ys, readings) if r.get("pump_state")]
            if px:
                ax.scatter(px, py, color="#0284C7", s=20, zorder=5, label="Bơm đang bật")
            ax.set_ylim(0, 100)
            ax.set_ylabel("Độ ẩm (%)", fontsize=9)
        elif metric == "Nhiệt độ (°C)":
            ys = [float(r["temperature"]) for r in readings]
            t_max = float(crop["temp_max"])
            ax.axhline(t_max, color="#DC2626", linestyle="--", linewidth=1.1, label=f"Ngưỡng tối đa ({t_max:.1f}°C)")
            ax.plot(xs, ys, color="#B45309", linewidth=2.0, label="Nhiệt độ không khí (°C)")
            ax.set_ylabel("°C", fontsize=9)
        elif metric == "Ánh sáng (lux)":
            ys = [float(r["light_lux"]) for r in readings]
            l_min, l_max = int(crop["light_min"]), int(crop["light_max"])
            ax.axhspan(l_min, l_max, color="#DBEAFE", alpha=0.45, label=f"Tối ưu ({l_min:,}–{l_max:,} lx)")
            ax.plot(xs, ys, color="#1D4ED8", linewidth=2.0, label="Ánh sáng (lux)")
            ax.set_ylabel("lux", fontsize=9)
        else:
            ys = [float(r["air_humidity"]) for r in readings]
            ax.plot(xs, ys, color="#0E7490", linewidth=2.0, label="Độ ẩm không khí (%)")
            ax.set_ylim(0, 100)
            ax.set_ylabel("%", fontsize=9)

        ax.set_title(f"Biểu đồ lịch sử {metric} — Cây {crop['name']}", fontsize=10, fontweight="bold", color="#0F172A", pad=8)
        ax.xaxis.set_major_locator(AutoDateLocator(minticks=4, maxticks=10))
        ax.xaxis.set_major_formatter(DateFormatter(date_fmt))
        ax.legend(loc="best", fontsize=8, frameon=True, facecolor="#FFFFFF", edgecolor="#CBD5E1")
        self.figure.tight_layout(pad=1.2)
        self.canvas.draw_idle()


class WeatherRainChart(BaseChartWidget):
    """Biểu đồ cột xác suất mưa 24h tới (Open-Meteo)."""
    def __init__(self, parent=None) -> None:
        super().__init__(width=5.0, height=2.2, dpi=100, with_toolbar=False, parent=parent)

    def update_data(self, hourly_pairs: list[dict[str, Any]], rain_threshold: int = 60, city: str = "") -> None:
        self.figure.clear()
        ax = self.figure.add_subplot(111)
        _style_axes(ax)
        if not hourly_pairs:
            ax.text(0.5, 0.5, "Chưa có dữ liệu dự báo mưa theo giờ", ha="center", va="center", color="#64748B", transform=ax.transAxes)
            self.canvas.draw_idle()
            return
        pairs = hourly_pairs[:24]
        labels = [p.get("hour", "") for p in pairs]
        vals = [float(p.get("rain_prob", 0)) for p in pairs]
        colors = ["#DC2626" if v >= rain_threshold else "#3B82F6" for v in vals]
        ax.bar(range(len(vals)), vals, color=colors, width=0.72, alpha=0.9)
        ax.axhline(rain_threshold, color="#B91C1C", linestyle="--", linewidth=1.0, label=f"Ngưỡng hoãn tưới ({rain_threshold}%)")
        step = max(1, len(labels) // 8)
        ax.set_xticks(range(0, len(labels), step))
        ax.set_xticklabels(labels[::step], fontsize=7, rotation=0)
        ax.set_ylim(0, 105)
        ax.set_ylabel("% mưa", fontsize=8)
        ax.set_title(f"Xác suất mưa 24h tới — {city}", fontsize=9, fontweight="bold", color="#0F172A", pad=5)
        ax.legend(loc="upper right", fontsize=7, frameon=True, facecolor="#FFFFFF", edgecolor="#CBD5E1")
        self.figure.tight_layout(pad=0.9)
        self.canvas.draw_idle()


class MlTrendChart(BaseChartWidget):
    """Biểu đồ hồi quy tuyến tính xu hướng độ ẩm đất + dự báo 6h tới."""
    def __init__(self, parent=None) -> None:
        super().__init__(width=5.0, height=2.2, dpi=100, with_toolbar=False, parent=parent)

    def update_data(self, engine, crop: dict[str, Any]) -> None:
        self.figure.clear()
        ax = self.figure.add_subplot(111)
        _style_axes(ax)
        s_min = float(crop["soil_min"])
        if engine.reg_curve_x and engine.reg_curve_y:
            ax.plot(engine.reg_curve_x, engine.reg_curve_y, "o", color="#1F6F4A", markersize=3.5, alpha=0.75, label="Mẫu thực tế")
            ax.plot(engine.reg_curve_x, engine.reg_pred_y, "-", color="#1D4ED8", linewidth=1.8, label="Đường hồi quy")
            if engine.future_x and engine.future_y:
                ax.plot(engine.future_x, engine.future_y, "--", color="#B45309", linewidth=1.8, label="Dự báo +6h")
            ax.axhline(s_min, color="#DC2626", linestyle=":", linewidth=1.1, label=f"Ngưỡng tưới ({s_min:.0f}%)")
            ax.axvline(0.0, color="#64748B", linestyle="-", linewidth=0.8, alpha=0.7)
            ax.set_ylim(0, 100)
            ax.set_xlabel("Giờ tương đối (0 = Hiện tại)", fontsize=8)
            ax.set_ylabel("Độ ẩm (%)", fontsize=8)
            ax.set_title(f"Xu hướng & dự báo độ ẩm đất ({crop['name']})", fontsize=9, fontweight="bold", color="#0F172A", pad=5)
            ax.legend(loc="best", fontsize=6.8, frameon=True, facecolor="#FFFFFF", edgecolor="#CBD5E1", ncol=2)
        else:
            ax.text(0.5, 0.5, "Cần ít nhất 6 mẫu cảm biến để vẽ đường hồi quy", ha="center", va="center", color="#64748B", transform=ax.transAxes)
        self.figure.tight_layout(pad=0.9)
        self.canvas.draw_idle()


def render_summary_chart_png(readings: list[dict[str, Any]], crop: dict[str, Any], out_path: str | Path) -> None:
    """Sinh ảnh PNG biểu đồ tổng hợp độ ẩm đất & nhiệt độ dùng cho xuất PDF."""
    fig = Figure(figsize=(7.5, 3.3), dpi=140, facecolor="#FFFFFF")
    ax1, ax2 = fig.subplots(2, 1, sharex=True)
    _style_axes(ax1)
    _style_axes(ax2)

    if readings:
        xs = _parse_ts([r["timestamp"] for r in readings[-120:]])
        soil = [float(r["soil_moisture"]) for r in readings[-120:]]
        temp = [float(r["temperature"]) for r in readings[-120:]]
        s_min, s_max = float(crop["soil_min"]), float(crop["soil_max"])
        t_max = float(crop["temp_max"])

        ax1.axhspan(s_min, s_max, color="#DCFCE7", alpha=0.5, label=f"An toàn ({s_min:.0f}–{s_max:.0f}%)")
        ax1.plot(xs, soil, color="#1F6F4A", linewidth=1.6, label="Độ ẩm đất (%)")
        ax1.set_ylim(0, 100)
        ax1.set_ylabel("%")
        ax1.set_title(f"Độ ẩm đất & Nhiệt độ — Cây {crop['name']}", fontsize=10, fontweight="bold")
        ax1.legend(loc="upper right", fontsize=7)

        ax2.axhline(t_max, color="#DC2626", linestyle="--", linewidth=0.9, label=f"Max {t_max:.0f}°C")
        ax2.plot(xs, temp, color="#B45309", linewidth=1.6, label="Nhiệt độ (°C)")
        ax2.set_ylabel("°C")
        ax2.xaxis.set_major_locator(AutoDateLocator(minticks=4, maxticks=8))
        ax2.xaxis.set_major_formatter(DateFormatter("%d/%m %H:%M"))
        ax2.legend(loc="upper right", fontsize=7)
    else:
        ax1.text(0.5, 0.5, "Không có dữ liệu", ha="center", va="center", transform=ax1.transAxes)
        ax2.axis("off")

    fig.tight_layout(pad=1.0)
    fig.savefig(str(out_path), dpi=140, facecolor="#FFFFFF", bbox_inches="tight")
