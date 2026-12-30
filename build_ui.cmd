@echo off
chcp 65001 >nul
setlocal

set "ROOT=%~dp0"
set "UI_IN=%ROOT%ui\main_window.ui"
set "PY_OUT=%ROOT%ui\ui_main_window.py"

echo ================================================================
echo   SMARTPLANT MONITOR - XUAT GIAO DIEN TU QT DESIGNER (.ui -^> .py)
echo ================================================================
echo.

if not exist "%UI_IN%" (
    echo [LOI] Khong tim thay file: "%UI_IN%"
    pause
    exit /b 1
)

if exist "%ROOT%.venv\Scripts\pyuic6.exe" goto USE_VENV_PYUIC
where pyuic6 >nul 2>nul
if %errorlevel%==0 goto USE_SYS_PYUIC
if exist "%ROOT%.venv\Scripts\python.exe" goto USE_VENV_PYMOD
where python >nul 2>nul
if %errorlevel%==0 goto USE_SYS_PYMOD

echo [LOI] Khong tim thay pyuic6 hoac Python da cai PyQt6.
echo Hay cai thu vien truoc bang lenh: pip install PyQt6
pause
exit /b 1

:USE_VENV_PYUIC
echo [INFO] Dang su dung: .venv\Scripts\pyuic6.exe
"%ROOT%.venv\Scripts\pyuic6.exe" -x "%UI_IN%" -o "%PY_OUT%"
goto CHECK_RESULT

:USE_SYS_PYUIC
echo [INFO] Dang su dung: pyuic6 he thong
pyuic6 -x "%UI_IN%" -o "%PY_OUT%"
goto CHECK_RESULT

:USE_VENV_PYMOD
echo [INFO] Dang su dung: .venv\Scripts\python.exe -m PyQt6.uic.pyuic
"%ROOT%.venv\Scripts\python.exe" -m PyQt6.uic.pyuic -x "%UI_IN%" -o "%PY_OUT%"
goto CHECK_RESULT

:USE_SYS_PYMOD
echo [INFO] Dang su dung: python -m PyQt6.uic.pyuic
python -m PyQt6.uic.pyuic -x "%UI_IN%" -o "%PY_OUT%"
goto CHECK_RESULT

:CHECK_RESULT
if not %errorlevel%==0 (
    echo.
    echo [LOI] Xuat giao dien THAT BAI! Hay kiem tra da cai PyQt6 chua.
    pause
    exit /b 1
)

echo.
echo [THANH CONG] Da tao file: "%PY_OUT%"
echo Ban co the kiem tra nhanh bang lenh: python "%PY_OUT%"
echo.
pause
endlocal
