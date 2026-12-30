@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion

set "ROOT=%~dp0"
cd /d "%ROOT%"

echo ================================================================
echo   SMARTPLANT MONITOR - CAI DAT TU DONG ^& KHOI CHAY UNG DUNG
echo   Sinh vien: Bui Ngoc Ai Van ^| MSSV: 24119214
echo ================================================================
echo.

set "PY_CMD="
where py >nul 2>nul
if %errorlevel%==0 (
    for %%V in (3.12 3.13 3.14 3) do (
        if not defined PY_CMD (
            py -%%V --version >nul 2>nul
            if !errorlevel!==0 set "PY_CMD=py -%%V"
        )
    )
)
if not defined PY_CMD (
    where python >nul 2>nul
    if %errorlevel%==0 set "PY_CMD=python"
)
if not defined PY_CMD (
    echo [LOI] Khong tim thay Python tren may.
    echo Vui long cai Python 3.12+ va tick "Add Python to PATH".
    pause
    exit /b 1
)

echo [INFO] Trinh thong dich Python: %PY_CMD%

if not exist "%ROOT%.venv\Scripts\python.exe" (
    echo [INFO] Dang tao moi truong ao .venv...
    %PY_CMD% -m venv "%ROOT%.venv"
    if not %errorlevel%==0 (
        echo [LOI] Khong the tao moi truong ao .venv.
        pause
        exit /b 1
    )
)

set "VENV_PY=%ROOT%.venv\Scripts\python.exe"
set "VENV_PYUIC=%ROOT%.venv\Scripts\pyuic6.exe"

echo [INFO] Dang nang cap pip va cai dat thu vien tu requirements.txt...
"%VENV_PY%" -m pip install --upgrade pip >nul 2>nul
"%VENV_PY%" -m pip install -r "%ROOT%requirements.txt"
if not %errorlevel%==0 (
    echo [LOI] Cai dat thu vien THAT BAI. Kiem tra ket noi Internet.
    pause
    exit /b 1
)

if exist "%ROOT%ui\main_window.ui" (
    echo [INFO] Dang bien dich ui\main_window.ui -^> ui\ui_main_window.py...
    if exist "%VENV_PYUIC%" (
        "%VENV_PYUIC%" "%ROOT%ui\main_window.ui" -o "%ROOT%ui\ui_main_window.py"
    ) else (
        "%VENV_PY%" -m PyQt6.uic.pyuic "%ROOT%ui\main_window.ui" -o "%ROOT%ui\ui_main_window.py"
    )
    if not %errorlevel%==0 (
        echo [CANH BAO] Bien dich .ui that bai; ung dung se dung uic.loadUi thay the.
    )
)

if not exist "%ROOT%data" mkdir "%ROOT%data"

echo.
echo [INFO] Dang khoi chay SmartPlant Monitor...
"%VENV_PY%" "%ROOT%main.py"
if not %errorlevel%==0 (
    echo.
    echo [LOI] Ung dung dung voi ma loi %errorlevel%.
    pause
)

endlocal
