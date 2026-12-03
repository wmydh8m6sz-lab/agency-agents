@echo off
chcp 65001 >nul
rem Przeciagnij paczke zip (albo folder z toc.dat) na ten plik.
rem Wyniki trafiaja do folderu "wyniki" obok paczki.
set "HERE=%~dp0"
if not exist "%HERE%paczka2bom.py" (
  echo Brak paczka2bom.py obok uruchom.bat.
  echo uruchom.bat musi lezec w folderze app razem z paczka2bom.py, topsolid6.py i config.
  echo Na pulpit zrob SKROT: prawy klik na uruchom.bat - Wyslij do - Pulpit utworz skrot.
  pause
  exit /b
)
where py >nul 2>nul && (set "PY=py -3") || (set "PY=python")
%PY% -c "import numpy, openpyxl, reportlab, PIL" 2>nul || %PY% -m pip install --user numpy openpyxl reportlab pillow
if "%~1"=="" (
  echo Przeciagnij paczke zip albo folder na plik uruchom.bat
  pause
  exit /b
)
for %%F in (%*) do %PY% "%HERE%paczka2bom.py" "%%~F" --out "%%~dpFwyniki"
echo.
pause
