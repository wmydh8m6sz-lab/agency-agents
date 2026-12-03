@echo off
chcp 65001 >nul
rem Przeciagnij paczke zip (albo folder z toc.dat) na ten plik.
rem Wyniki trafiaja do folderu "wyniki" obok paczki.
set "HERE=%~dp0"
where py >nul 2>nul && (set "PY=py -3") || (set "PY=python")
%PY% -c "import numpy, openpyxl" 2>nul || %PY% -m pip install --user numpy openpyxl
if "%~1"=="" (
  echo Przeciagnij paczke zip albo folder na plik uruchom.bat
  pause
  exit /b
)
for %%F in (%*) do %PY% "%HERE%paczka2bom.py" "%%~F" --out "%%~dpFwyniki"
echo.
pause
