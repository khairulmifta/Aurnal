@echo off
setlocal EnableExtensions
rem Sekali klik: membuat ZIP lengkap dan ZIP ringan di folder RILIS. Proyek, log, dan pengaturan pribadi tidak ikut.
title Aurnal
chcp 65001 >nul 2>&1
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "SISTEM=%~dp0"
set "AURNAL_TANPA_JEDA=1"
set "JENIS=%*"
if not defined JENIS set "JENIS=--jenis keduanya"
call "%SISTEM%Aurnal.bat" buat-zip %JENIS%
echo.
pause
exit /b 0
