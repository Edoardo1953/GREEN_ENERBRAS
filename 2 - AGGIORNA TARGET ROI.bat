@echo off
chcp 65001 >nul
echo ========================================================
echo   Aggiornamento Target ROI Annuo (GREEN_ENERBRAS)
echo ========================================================
echo.
powershell.exe -ExecutionPolicy Bypass -File "%~dp0update_roi.ps1"
echo.
pause
