"""
app/exporter.py — Xuất báo cáo Excel (.xlsx) 3 sheet chuyên nghiệp bằng openpyxl
(công thức tiếng Anh chuẩn quốc tế, tô màu điều kiện, biểu đồ nhúng)
và PDF (.pdf) chuẩn Unicode tiếng Việt bằng Qt QPrinter + QTextDocument.
"""
from __future__ import annotations

import html
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.chart import LineChart, Reference
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app import AUTHOR_LABEL
from app.charts import render_summary_chart_png

THIN_BORDER = Border(
    left=Side(style="thin", color="CBD5E1"),
    right=Side(style="thin", color="CBD5E1"),
    top=Side(style="thin", color="CBD5E1"),
    bottom=Side(style="thin", color="CBD5E1"),
)
HEADER_FILL = PatternFill("solid", fgColor="1F6F4A")
SUBHEADER_FILL = PatternFill("solid", fgColor="E8EDF2")
ALT_FILL = PatternFill("solid", fgColor="F8FAFC")
WARN_FILL = PatternFill("solid", fgColor="FEF3C7")
DANGER_FILL = PatternFill("solid", fgColor="FEE2E2")
OK_FILL = PatternFill("solid", fgColor="DCFCE7")


def _autofit_columns(ws, min_width: int = 12, max_width: int = 48) -> None:
    for col in ws.columns:
        col_letter = get_column_letter(col[0].column)
        best = min_width
        for cell in col:
            val = cell.value
            if val is not None and not str(val).startswith("="):
                best = max(best, min(max_width, len(str(val)) + 3))
        ws.column_dimensions[col_letter].width = best


def export_excel_report(
    filepath: str | Path,
    readings: list[dict[str, Any]],
    events: list[dict[str, Any]],
    crop: dict[str, Any],
    station_name: str,
    date_from: str,
    date_to: str,
    include_student_info: bool = True,
) -> Path:
    """Xuất file .xlsx 3 sheet: Tổng quan, Dữ liệu cảm biến, Nhật ký sự kiện."""
    out = Path(filepath)
    wb = openpyxl.Workbook()

    # ---------- SHEET 1: TỔNG QUAN ----------
    ws_sum = wb.active
    ws_sum.title = "Tổng quan"
    ws_sum.views.sheetView[0].showGridLines = True

    ws_sum.merge_cells("A1:F1")
    title_cell = ws_sum["A1"]
    title_cell.value = "BÁO CÁO GIÁM SÁT SMARTPLANT MONITOR"
    title_cell.font = Font(name="Calibri", size=16, bold=True, color="FFFFFF")
    title_cell.fill = HEADER_FILL
    title_cell.alignment = Alignment(horizontal="center", vertical="center")
    ws_sum.row_dimensions[1].height = 34

    info_rows = [
        ("Trạm giám sát", station_name, "Cây trồng đang theo dõi", crop["name"]),
        ("Từ ngày", date_from, "Đến ngày", date_to),
        ("Ngưỡng bật bơm (<)", f"{crop['soil_min']:.1f} %", "Ngưỡng tắt bơm (>)", f"{crop['soil_max']:.1f} %"),
        ("Nhiệt độ tối đa", f"{crop['temp_max']:.1f} °C", "Ánh sáng tối ưu", f"{crop['light_min']:,} – {crop['light_max']:,} lx"),
        ("Thời điểm xuất", datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "Tổng mẫu / Sự kiện", f"{len(readings)} / {len(events)}"),
    ]
    r_idx = 3
    for k1, v1, k2, v2 in info_rows:
        ws_sum.cell(r_idx, 1, k1).font = Font(bold=True, color="334155")
        ws_sum.cell(r_idx, 1).fill = SUBHEADER_FILL
        ws_sum.cell(r_idx, 2, v1)
        ws_sum.cell(r_idx, 4, k2).font = Font(bold=True, color="334155")
        ws_sum.cell(r_idx, 4).fill = SUBHEADER_FILL
        ws_sum.cell(r_idx, 5, v2)
        for col in (1, 2, 4, 5):
            ws_sum.cell(r_idx, col).border = THIN_BORDER
            ws_sum.cell(r_idx, col).alignment = Alignment(vertical="center")
        ws_sum.row_dimensions[r_idx].height = 20
        r_idx += 1

    # ---------- SHEET 2: DỮ LIỆU CẢM BIẾN ----------
    ws_data = wb.create_sheet("Dữ liệu cảm biến")
    headers = ["ID", "Thời gian", "Độ ẩm đất (%)", "Nhiệt độ (°C)", "Ánh sáng (lx)", "Độ ẩm KK (%)", "Trạng thái bơm", "Nguồn", "Cây trồng"]
    ws_data.append(headers)
    for col_i in range(1, len(headers) + 1):
        c = ws_data.cell(1, col_i)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEADER_FILL
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = THIN_BORDER
    ws_data.row_dimensions[1].height = 24
    ws_data.freeze_panes = "A2"

    for i, r in enumerate(readings, start=2):
        row_vals = [
            r.get("id", i - 1),
            r.get("timestamp", ""),
            float(r.get("soil_moisture", 0)),
            float(r.get("temperature", 0)),
            int(r.get("light_lux", 0)),
            float(r.get("air_humidity", 0)),
            "BẬT" if r.get("pump_state") else "TẮT",
            r.get("source", ""),
            r.get("crop_name", crop["name"]),
        ]
        ws_data.append(row_vals)
        fill = ALT_FILL if i % 2 == 1 else None
        for col_i in range(1, len(headers) + 1):
            cell = ws_data.cell(i, col_i)
            cell.border = THIN_BORDER
            if fill:
                cell.fill = fill
            if col_i in (1, 7, 8):
                cell.alignment = Alignment(horizontal="center")
        ws_data.cell(i, 3).number_format = "0.0"
        ws_data.cell(i, 4).number_format = "0.0"
        ws_data.cell(i, 5).number_format = "#,##0"
        ws_data.cell(i, 6).number_format = "0.0"

    last_row = max(2, len(readings) + 1)
    if readings:
        ws_data.conditional_formatting.add(
            f"C2:C{last_row}",
            CellIsRule(operator="lessThan", formula=[str(crop["soil_min"])], fill=DANGER_FILL),
        )
        ws_data.conditional_formatting.add(
            f"C2:C{last_row}",
            CellIsRule(operator="greaterThan", formula=[str(crop["soil_max"])], fill=WARN_FILL),
        )
        ws_data.conditional_formatting.add(
            f"D2:D{last_row}",
            CellIsRule(operator="greaterThan", formula=[str(crop["temp_max"])], fill=DANGER_FILL),
        )
    _autofit_columns(ws_data)

    # Bảng thống kê động bằng công thức Excel trên Sheet 1
    stat_hdr_row = 9
    ws_sum.cell(stat_hdr_row, 1, "CHỈ SỐ THỐNG KÊ (CÔNG THỨC ĐỘNG)").font = Font(bold=True, color="FFFFFF")
    ws_sum.merge_cells(start_row=stat_hdr_row, start_column=1, end_row=stat_hdr_row, end_column=5)
    ws_sum.cell(stat_hdr_row, 1).fill = HEADER_FILL
    ws_sum.cell(stat_hdr_row, 1).alignment = Alignment(horizontal="center", vertical="center")
    ws_sum.row_dimensions[stat_hdr_row].height = 22

    sub_headers = ["Thông số", "Trung bình", "Cao nhất", "Thấp nhất", "Ghi chú"]
    for ci, sh in enumerate(sub_headers, start=1):
        c = ws_sum.cell(stat_hdr_row + 1, ci, sh)
        c.font = Font(bold=True, color="0F172A")
        c.fill = SUBHEADER_FILL
        c.border = THIN_BORDER
        c.alignment = Alignment(horizontal="center")

    dname = "'Dữ liệu cảm biến'"
    metric_rows = [
        ("Độ ẩm đất (%)", "C", "0.0", f"Vùng an toàn: {crop['soil_min']:.0f}–{crop['soil_max']:.0f}%"),
        ("Nhiệt độ (°C)", "D", "0.0", f"Tối đa: ≤ {crop['temp_max']:.1f}°C"),
        ("Ánh sáng (lux)", "E", "#,##0", f"Tối ưu: {crop['light_min']:,}–{crop['light_max']:,} lx"),
        ("Độ ẩm không khí (%)", "F", "0.0", "Theo cảm biến / API"),
    ]
    for idx, (label, col_let, num_fmt, note) in enumerate(metric_rows):
        rr = stat_hdr_row + 2 + idx
        ws_sum.cell(rr, 1, label).border = THIN_BORDER
        if readings:
            c_avg = ws_sum.cell(rr, 2, f"=AVERAGE({dname}!{col_let}2:{col_let}{last_row})")
            c_max = ws_sum.cell(rr, 3, f"=MAX({dname}!{col_let}2:{col_let}{last_row})")
            c_min = ws_sum.cell(rr, 4, f"=MIN({dname}!{col_let}2:{col_let}{last_row})")
        else:
            c_avg = ws_sum.cell(rr, 2, 0)
            c_max = ws_sum.cell(rr, 3, 0)
            c_min = ws_sum.cell(rr, 4, 0)
        for c in (c_avg, c_max, c_min):
            c.number_format = num_fmt
            c.border = THIN_BORDER
            c.alignment = Alignment(horizontal="right")
        ws_sum.cell(rr, 5, note).border = THIN_BORDER

    pump_row = stat_hdr_row + 6
    ws_sum.cell(pump_row, 1, "Số mẫu bơm ở trạng thái BẬT").font = Font(bold=True)
    ws_sum.cell(pump_row, 1).border = THIN_BORDER
    c_cnt = ws_sum.cell(pump_row, 2, f'=COUNTIF({dname}!G2:G{last_row},"BẬT")' if readings else 0)
    c_cnt.number_format = "#,##0"
    c_cnt.border = THIN_BORDER
    c_cnt.alignment = Alignment(horizontal="right")
    ws_sum.cell(pump_row, 3, "Mẫu").border = THIN_BORDER
    ws_sum.cell(pump_row, 4, f'=COUNTIF({dname}!G2:G{last_row},"TẮT")' if readings else 0).border = THIN_BORDER
    ws_sum.cell(pump_row, 5, "Cột D là số mẫu bơm TẮT").border = THIN_BORDER

    # Biểu đồ nhúng LineChart trên Sheet Tổng quan (tối đa 60 mẫu cuối cho dễ đọc)
    if len(readings) >= 2:
        chart = LineChart()
        chart.title = f"Xu hướng độ ẩm đất (%) — {crop['name']}"
        chart.y_axis.title = "%"
        chart.y_axis.scaling.min = 0
        chart.y_axis.scaling.max = 100
        chart.style = 10
        chart.width = 21
        chart.height = 9.5
        start_chart_row = max(2, last_row - 59)
        data_ref = Reference(ws_data, min_col=3, min_row=start_chart_row, max_row=last_row)
        chart.add_data(data_ref, titles_from_data=False)
        chart.series[0].title = openpyxl.chart.series.SeriesLabel(v="Độ ẩm đất (%)")
        chart.series[0].graphicalProperties.line.solidFill = "1F6F4A"
        cats_ref = Reference(ws_data, min_col=2, min_row=start_chart_row, max_row=last_row)
        chart.set_categories(cats_ref)
        ws_sum.add_chart(chart, "A18")

    if include_student_info:
        ws_sum.merge_cells("A36:E36")
        fc = ws_sum["A36"]
        fc.value = f"Sinh viên thực hiện: {AUTHOR_LABEL}"
        fc.font = Font(italic=True, bold=True, color="0F172A")
        fc.alignment = Alignment(horizontal="right")

    _autofit_columns(ws_sum, min_width=15, max_width=34)

    # ---------- SHEET 3: NHẬT KÝ SỰ KIỆN ----------
    ws_evt = wb.create_sheet("Nhật ký sự kiện")
    ev_headers = ["Thời gian", "Mức độ", "Nhóm", "Chế độ", "Nội dung chi tiết"]
    ws_evt.append(ev_headers)
    for col_i in range(1, len(ev_headers) + 1):
        c = ws_evt.cell(1, col_i)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEADER_FILL
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = THIN_BORDER
    ws_evt.row_dimensions[1].height = 24
    ws_evt.freeze_panes = "A2"

    for i, ev in enumerate(events, start=2):
        ws_evt.append([
            ev.get("timestamp", ""),
            ev.get("level", "INFO"),
            ev.get("category", ""),
            ev.get("mode", ""),
            ev.get("message", ""),
        ])
        lvl = str(ev.get("level", "INFO")).upper()
        for col_i in range(1, len(ev_headers) + 1):
            cell = ws_evt.cell(i, col_i)
            cell.border = THIN_BORDER
            if col_i == 2:
                cell.alignment = Alignment(horizontal="center")
                if lvl == "CRITICAL":
                    cell.fill = DANGER_FILL
                elif lvl == "WARNING":
                    cell.fill = WARN_FILL
                else:
                    cell.fill = OK_FILL
    _autofit_columns(ws_evt, min_width=14, max_width=70)

    wb.save(str(out))
    return out


def export_pdf_report(
    filepath: str | Path,
    readings: list[dict[str, Any]],
    events: list[dict[str, Any]],
    crop: dict[str, Any],
    station_name: str,
    date_from: str,
    date_to: str,
    include_chart: bool = True,
    include_student_info: bool = True,
) -> Path:
    """Xuất PDF chuẩn Unicode tiếng Việt qua PyQt6 QPrinter + QTextDocument."""
    from PyQt6.QtCore import QUrl
    from PyQt6.QtGui import QImage, QPageSize, QTextDocument
    from PyQt6.QtPrintSupport import QPrinter

    out = Path(filepath)

    if readings:
        soils = [float(r["soil_moisture"]) for r in readings]
        temps = [float(r["temperature"]) for r in readings]
        lights = [float(r["light_lux"]) for r in readings]
        hums = [float(r["air_humidity"]) for r in readings]
        pump_cnt = sum(1 for r in readings if r.get("pump_state"))
        stat_html = f"""
        <table width="100%" cellspacing="0" cellpadding="6" style="border-collapse:collapse; margin-top:8px;">
          <tr style="background-color:#1F6F4A; color:#FFFFFF;">
            <th align="left">Thông số</th><th align="right">Trung bình</th><th align="right">Cao nhất</th><th align="right">Thấp nhất</th>
          </tr>
          <tr><td style="border:1px solid #CBD5E1;">Độ ẩm đất (%)</td><td align="right" style="border:1px solid #CBD5E1;">{sum(soils)/len(soils):.1f}</td><td align="right" style="border:1px solid #CBD5E1;">{max(soils):.1f}</td><td align="right" style="border:1px solid #CBD5E1;">{min(soils):.1f}</td></tr>
          <tr style="background-color:#F8FAFC;"><td style="border:1px solid #CBD5E1;">Nhiệt độ (°C)</td><td align="right" style="border:1px solid #CBD5E1;">{sum(temps)/len(temps):.1f}</td><td align="right" style="border:1px solid #CBD5E1;">{max(temps):.1f}</td><td align="right" style="border:1px solid #CBD5E1;">{min(temps):.1f}</td></tr>
          <tr><td style="border:1px solid #CBD5E1;">Ánh sáng (lux)</td><td align="right" style="border:1px solid #CBD5E1;">{sum(lights)/len(lights):,.0f}</td><td align="right" style="border:1px solid #CBD5E1;">{max(lights):,.0f}</td><td align="right" style="border:1px solid #CBD5E1;">{min(lights):,.0f}</td></tr>
          <tr style="background-color:#F8FAFC;"><td style="border:1px solid #CBD5E1;">Độ ẩm không khí (%)</td><td align="right" style="border:1px solid #CBD5E1;">{sum(hums)/len(hums):.1f}</td><td align="right" style="border:1px solid #CBD5E1;">{max(hums):.1f}</td><td align="right" style="border:1px solid #CBD5E1;">{min(hums):.1f}</td></tr>
        </table>
        <p style="font-size:10px; color:#334155;">Tổng số mẫu cảm biến: <b>{len(readings)}</b> &nbsp;|&nbsp; Số mẫu máy bơm đang BẬT: <b>{pump_cnt}</b></p>
        """
    else:
        stat_html = "<p style='color:#64748B;'>Không có dữ liệu cảm biến trong khoảng thời gian đã chọn.</p>"

    doc = QTextDocument()
    chart_html = ""
    tmp_chart = None
    if include_chart and readings:
        tmp_file = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        tmp_chart = Path(tmp_file.name)
        tmp_file.close()
        render_summary_chart_png(readings, crop, tmp_chart)
        img = QImage(str(tmp_chart))
        if not img.isNull():
            doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl("spm_chart.png"), img)
            chart_html = '<h3 style="color:#145334; margin-top:14px;">2. Biểu đồ độ ẩm đất &amp; nhiệt độ</h3><p align="center"><img src="spm_chart.png" width="500"/></p>'

    ev_rows_html = ""
    for ev in events[:20]:
        lvl = str(ev.get("level", "INFO")).upper()
        bg = "#FEE2E2" if lvl == "CRITICAL" else ("#FEF3C7" if lvl == "WARNING" else "#DCFCE7")
        ev_rows_html += (
            f"<tr>"
            f"<td style='border:1px solid #CBD5E1; font-size:9px;'>{html.escape(str(ev.get('timestamp','')))}</td>"
            f"<td align='center' style='border:1px solid #CBD5E1; background-color:{bg}; font-size:9px;'><b>{html.escape(lvl)}</b></td>"
            f"<td style='border:1px solid #CBD5E1; font-size:9px;'>{html.escape(str(ev.get('category','')))}</td>"
            f"<td style='border:1px solid #CBD5E1; font-size:9px;'>{html.escape(str(ev.get('message','')))}</td>"
            f"</tr>"
        )
    if not ev_rows_html:
        ev_rows_html = "<tr><td colspan='4' align='center' style='border:1px solid #CBD5E1; color:#64748B;'>Chưa có sự kiện trong kỳ báo cáo.</td></tr>"

    footer_html = (
        f'<hr style="border:0; border-top:1px solid #CBD5E1; margin-top:16px;"/>'
        f'<p align="right" style="font-size:10px; color:#0F172A;"><b>{html.escape(AUTHOR_LABEL)}</b></p>'
        if include_student_info else ""
    )

    body = f"""
    <div style="font-family:'Segoe UI','Arial',sans-serif; color:#1E293B;">
      <table width="100%" cellspacing="0" cellpadding="10" style="background-color:#1F6F4A; color:#FFFFFF;">
        <tr><td>
          <h2 style="margin:0; color:#FFFFFF;">BÁO CÁO GIÁM SÁT SMARTPLANT MONITOR</h2>
          <p style="margin:4px 0 0 0; font-size:10px; color:#E2F7EB;">Trạm: {html.escape(station_name)} &nbsp;|&nbsp; Cây trồng: {html.escape(crop['name'])} &nbsp;|&nbsp; Thời gian: {html.escape(date_from)} → {html.escape(date_to)}</p>
        </td></tr>
      </table>

      <p style="font-size:10px; margin-top:8px; color:#475569;">
        Ngưỡng bật bơm: <b>{crop['soil_min']:.1f}%</b> &nbsp;|&nbsp;
        Ngưỡng tắt bơm: <b>{crop['soil_max']:.1f}%</b> &nbsp;|&nbsp;
        Nhiệt độ tối đa: <b>{crop['temp_max']:.1f}°C</b> &nbsp;|&nbsp;
        Ánh sáng tối ưu: <b>{crop['light_min']:,} – {crop['light_max']:,} lx</b><br/>
        Ngày xuất báo cáo: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
      </p>

      <h3 style="color:#145334; margin-top:12px;">1. Tóm tắt thống kê cảm biến</h3>
      {stat_html}
      {chart_html}

      <h3 style="color:#145334; margin-top:14px;">{'3' if chart_html else '2'}. Nhật ký sự kiện &amp; cảnh báo (tối đa 20 dòng gần nhất)</h3>
      <table width="100%" cellspacing="0" cellpadding="5" style="border-collapse:collapse;">
        <tr style="background-color:#E8EDF2;">
          <th align="left" width="22%" style="border:1px solid #CBD5E1; font-size:9px;">Thời gian</th>
          <th align="center" width="12%" style="border:1px solid #CBD5E1; font-size:9px;">Mức độ</th>
          <th align="left" width="16%" style="border:1px solid #CBD5E1; font-size:9px;">Nhóm</th>
          <th align="left" width="50%" style="border:1px solid #CBD5E1; font-size:9px;">Nội dung</th>
        </tr>
        {ev_rows_html}
      </table>
      {footer_html}
    </div>
    """
    doc.setHtml(body)

    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    printer.setOutputFileName(str(out))
    doc.print(printer)

    if tmp_chart and tmp_chart.exists():
        try:
            tmp_chart.unlink()
        except OSError:
            pass
    return out
