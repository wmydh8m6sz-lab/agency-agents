@echo off
chcp 65001 >nul
rem Zaznacz DWA pliki CSV (stary i nowy BOM) i przeciagnij je razem na ten plik.
rem Wynik: POROWNANIE_<stary>_vs_<nowy>.xlsx obok nowego pliku.
set "HERE=%~dp0"
if not exist "%HERE%porownaj.py" (
  echo Brak porownaj.py obok porownaj.bat - porownaj.bat musi lezec w folderze app.
  pause
  exit /b
)
set "PY="
py -3 -c "import sys" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys" >nul 2>nul && set "PY=python"
if not defined PY (
  echo NIE MA PYTHONA NA TYM KOMPUTERZE - zainstaluj z python.org, zaznacz Add python.exe to PATH.
  start "" "https://www.python.org/downloads/windows/"
  pause
  exit /b
)
%PY% -c "import openpyxl" 2>nul || %PY% -m pip install --user openpyxl
if "%~2"=="" (
  echo Zaznacz DWA pliki CSV ^(stary i nowy^) i przeciagnij je razem na porownaj.bat
  pause
  exit /b
)
%PY% "%HERE%porownaj.py" "%~1" "%~2"
echo.
pause
