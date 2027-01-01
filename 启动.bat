@echo off
cd /d "%~dp0"
where pythonw >nul 2>nul
if not errorlevel 1 (
    start "" pythonw "%~dp0musicdownloader_gui.pyw" %*
    exit /b
)
where pyw >nul 2>nul
if not errorlevel 1 (
    start "" pyw -3 "%~dp0musicdownloader_gui.pyw" %*
    exit /b
)
python "%~dp0musicdownloader_gui.pyw" %*
