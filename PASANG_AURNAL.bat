@echo off
setlocal EnableExtensions
rem Pemasangan pertama Aurnal. Python dan pustaka hanya dipasang bila Anda setuju.
title Aurnal
chcp 65001 >nul 2>&1
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "SISTEM=%~dp0"

if not exist "%SISTEM%aurnal.py" goto :belumekstrak
call :cari
if defined PYEXE goto :lanjut

echo.
echo  PEMASANGAN AURNAL
echo.
echo  Aurnal memerlukan Python, dan Python belum ada di komputer ini.
where winget >nul 2>&1
if errorlevel 1 goto :manual
choice /C YT /N /M " Pasang Python 3.13 sekarang lewat winget? Y = ya, T = tidak: "
if errorlevel 2 goto :manual
winget install --exact --id Python.Python.3.13
call :cari
if defined PYEXE goto :lanjut
echo.
echo [!] Python belum terdeteksi. Tutup jendela ini, lalu klik dua kali PASANG_AURNAL.bat sekali lagi.
echo     Bila masih sama, pasang dengan cara di bawah.

:manual
echo.
echo  Cara memasang Python sendiri:
echo    1. Buka https://www.python.org/downloads/ dan unduh Python untuk Windows.
echo    2. Saat memasang, centang "Add python.exe to PATH".
echo    3. Setelah selesai, klik dua kali PASANG_AURNAL.bat lagi.
echo.
pause
exit /b 2

:lanjut
%PYEXE% "%SISTEM%aurnal.py" pasang
echo.
pause
exit /b 0

:belumekstrak
echo.
echo [X] Berkas aurnal.py tidak ditemukan di folder ini.
echo     Bila ini dari ZIP, ekstrak dulu semua isinya: klik kanan ZIP, lalu Extract All.
echo.
pause
exit /b 1

:cari
rem --- cari Python 3.9 atau lebih baru (stub Microsoft Store tidak lolos uji ini) ---
set "PYEXE="
py -3 -c "import sys; sys.exit(0 if sys.version_info>=(3,9) else 1)" >nul 2>&1
if not errorlevel 1 set "PYEXE=py -3"
if defined PYEXE exit /b 0
python -c "import sys; sys.exit(0 if sys.version_info>=(3,9) else 1)" >nul 2>&1
if not errorlevel 1 set "PYEXE=python"
if defined PYEXE exit /b 0
for %%V in (314 313 312 311 310 39) do if not defined PYEXE if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" set PYEXE="%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
for %%V in (314 313 312 311 310 39) do if not defined PYEXE if exist "%ProgramFiles%\Python%%V\python.exe" set PYEXE="%ProgramFiles%\Python%%V\python.exe"
exit /b 0
