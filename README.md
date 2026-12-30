# SmartPlant Monitor — Trạm Theo Dõi Sức Khỏe Cây Trồng & Tưới Tiêu Thông Minh

**Sinh viên thực hiện:** Bùi Ngọc Ái Vân | **MSSV:** 24119214  
**Công nghệ:** Python 3.12+ · PyQt6 · Qt Designer · SQLite · matplotlib · scikit-learn · openpyxl · Open-Meteo API

---

## 1. Tính năng nổi bật

* **Giao diện doanh nghiệp sáng 6 trang (`QStackedWidget`):**
  1. **01 Tổng quan:** 4 thẻ KPI thời gian thực, điều khiển bơm nhanh `AUTO` / `MANUAL`, biểu đồ độ ẩm 24h và thẻ đánh giá sức khỏe ML.
  2. **02 Điều khiển & Ngưỡng:** Chọn nhanh & quản lý **nhiều hồ sơ cây trồng** (nạp sẵn **10** cây mặc định + thêm/sửa/xóa tùy ý), ngưỡng độ trễ `Hysteresis`, bảo vệ chống ngập, hoãn tưới khi dự báo mưa cao, lịch hẹn tưới, thanh trượt giả lập trực tiếp phục vụ bảo vệ đồ án.
  3. **03 Biểu đồ & Lịch sử:** Biểu đồ `matplotlib` tích hợp thanh Zoom/Pan, lọc theo `1h / 24h / 7 ngày / 30 ngày / Tùy chọn ngày`, thống kê TB/Max/Min/số lần bật bơm và xuất ảnh PNG.
  4. **04 Nhật ký & Cảnh báo:** Lọc/tìm kiếm nhật ký sự kiện theo mức độ (`INFO`, `WARNING`, `CRITICAL`), quản lý bảng dữ liệu cảm biến SQLite.
  5. **05 ML & Thời tiết API:** Gọi Open-Meteo API (8 thành phố Việt Nam, không cần API key) chạy nền bằng `QThread` + cache SQLite khi mất mạng; `DecisionTreeClassifier` phân loại sức khỏe theo **đặc trưng chuẩn hóa theo loại cây đang chọn** & `LinearRegression` dự báo tốc độ mất ẩm + thời gian chạm ngưỡng tưới.
  6. **06 Báo cáo & Cài đặt:** Xuất **Excel (`.xlsx`)** 3 sheet có công thức `AVERAGE`/`MAX`/`MIN`/`COUNTIF`, định dạng có điều kiện và biểu đồ nhúng; xuất **PDF (`.pdf`)** chuẩn Unicode tiếng Việt kèm biểu đồ; tạo dữ liệu mẫu 7 ngày, sao lưu / khôi phục `.db`.

* **Đổi nhanh nhiều cây trồng ở mọi trang:** Ô chọn `Cây:` nằm ngay trong khung **THÔNG TIN TRẠM** (Sidebar trái), đồng bộ hai chiều với trang 02, tự động cập nhật ngưỡng bơm, vùng an toàn trên biểu đồ và đánh giá ML.

---

## 2. Danh sách 10 hồ sơ cây trồng mặc định

| STT | Cây trồng | Bật bơm (`soil_min`) | Tắt bơm (`soil_max`) | Nhiệt độ max | Ánh sáng tối ưu (`lx`) |
| :-: | :--- | :-: | :-: | :-: | :-: |
| 1 | Cà chua | 35.0% | 65.0% | 34.0 °C | 10,000 – 45,000 |
| 2 | Xà lách | 50.0% | 75.0% | 26.0 °C | 6,000 – 25,000 |
| 3 | Hoa lan | 30.0% | 55.0% | 30.0 °C | 5,000 – 20,000 |
| 4 | Dâu tây | 45.0% | 70.0% | 25.0 °C | 12,000 – 35,000 |
| 5 | Ớt chuông | 40.0% | 65.0% | 32.0 °C | 12,000 – 40,000 |
| 6 | Dưa leo | 45.0% | 72.0% | 33.0 °C | 10,000 – 40,000 |
| 7 | Rau muống | 60.0% | 85.0% | 35.0 °C | 12,000 – 45,000 |
| 8 | Trầu bà (Nội thất) | 35.0% | 60.0% | 31.0 °C | 1,000 – 10,000 |
| 9 | Sen đá / Xương rồng | 12.0% | 30.0% | 38.0 °C | 15,000 – 55,000 |
| 10 | Húng quế / Bạc hà | 45.0% | 70.0% | 30.0 °C | 8,000 – 30,000 |

---

## 3. Cách cài đặt & chạy trên Windows

1. Giải nén thư mục `SmartPlantMonitor` vào ổ đĩa bất kỳ (ví dụ `D:\SmartPlantMonitor`).
2. **Nhấp đúp `install_and_run.cmd`** — script tự động:
   * Tìm Python 3.12 / 3.13 / 3.14 / `python` trên máy.
   * Tạo môi trường ảo `.venv` riêng (tránh lỗi `ModuleNotFoundError` hoặc xung đột `PATH`).
   * Cài đủ thư viện trong `requirements.txt`.
   * Biên dịch `ui\main_window.ui` → `ui\ui_main_window.py` và mở ứng dụng.
3. Nếu chỉnh sửa giao diện bằng **Qt Designer**, lưu lại `ui\main_window.ui` rồi chạy `build_ui.cmd`.

---

## 4. Cấu trúc dự án

```text
SmartPlantMonitor/
├── main.py                  # Điểm khởi chạy (Fusion + QSS @ASSETS@)
├── preview_ui.py            # Xem trước nhanh bố cục UI
├── requirements.txt
├── build_ui.cmd             # pyuic6 ui\main_window.ui -> ui\ui_main_window.py
├── install_and_run.cmd      # Tự tạo .venv, cài thư viện & chạy app
├── README.md
├── assets/                  # icon ứng dụng & SVG mũi tên SpinBox/ComboBox
├── data/                    # smartplant.db (tự tạo lần đầu chạy)
├── ui/
│   ├── main_window.ui       # File thiết kế Qt Designer (251 widget)
│   └── style.qss            # Stylesheet doanh nghiệp sáng
└── app/
    ├── __init__.py
    ├── database.py          # SQLite (5 bảng, 10 cây mặc định, CRUD, seed, backup)
    ├── simulator.py         # Mô phỏng vật lý & ghi đè thanh trượt
    ├── weather_api.py       # Open-Meteo API nền (QThread) + cache offline
    ├── ml_engine.py         # DecisionTreeClassifier + LinearRegression
    ├── charts.py            # 4 biểu đồ matplotlib nhúng + xuất PNG PDF
    ├── exporter.py          # Xuất Excel (.xlsx 3 sheet) & PDF Unicode
    ├── crop_dialog.py       # Hộp thoại Thêm / Sửa / Xóa hồ sơ cây trồng
    └── main_controller.py   # Điều phối Signal/Slot cả 6 trang
```
