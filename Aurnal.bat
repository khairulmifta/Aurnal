@echo off
setlocal EnableExtensions
rem Pembuka Aurnal. Tidak memasang atau menghapus apa pun. Argumen diteruskan ke aurnal.py.
title Aurnal
chcp 65001 >nul 2>&1
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "SISTEM=%~dp0"

if not exist "%SISTEM%aurnal.py" goto :belumekstrak
call :cari
if not defined PYEXE goto :tanpapython

%PYEXE% "%SISTEM%aurnal.py" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" if not defined AURNAL_TANPA_JEDA pause
exit /b %RC%

:tanpapython
echo.
echo [!] Python belum ada di komputer ini, jadi Aurnal belum bisa dibuka.
echo     Klik dua kali PASANG_AURNAL.bat di folder yang sama. Pemasangannya dipandu.
echo.
pause
exit /b 2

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
