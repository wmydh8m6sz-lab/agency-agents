@echo off
chcp 65001 >nul
rem Przeciagnij paczke zip (albo folder z toc.dat) na ten plik - mozna kilka/kilkanascie naraz.
rem Wyniki trafiaja do folderu "wyniki" obok paczki - folder otworzy sie sam na koniec.
set "HERE=%~dp0"
if not exist "%HERE%paczka2bom.py" (
  echo Brak paczka2bom.py obok uruchom.bat.
  echo Najpierw ROZPAKUJ caly zip paczka2bom ^(prawy klik - Wyodrebnij wszystkie^),
  echo nie uruchamiaj uruchom.bat z wnetrza zipa.
  echo Na pulpit zrob SKROT: prawy klik na uruchom.bat - Wyslij do - Pulpit utworz skrot.
  pause
  exit /b
)
set "PY="
py -3 -c "import sys" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys" >nul 2>nul && set "PY=python"
if not defined PY (
  echo.
  echo NIE MA PYTHONA NA TYM KOMPUTERZE.
  echo 1. Wejdz na python.org - Downloads - pobierz Python dla Windows.
  echo 2. W instalatorze ZAZNACZ na dole: Add python.exe to PATH, potem Install Now.
  echo 3. Przeciagnij paczke na uruchom.bat jeszcze raz.
  start "" "https://www.python.org/downloads/windows/"
  pause
  exit /b
)
%PY% -c "import numpy, openpyxl, reportlab, PIL" 2>nul || %PY% -m pip install --user numpy openpyxl reportlab pillow
if "%~1"=="" (
  echo Nie podano paczki.
  echo PRZECIAGNIJ plik zip od Lukasza ^(albo folder z toc.dat^) NA ikonke uruchom.bat,
  echo zamiast klikac uruchom.bat dwa razy.
  pause
  exit /b
)
:: wszystkie przeciagniete paczki naraz - przy 2+ meblach powstaje tez ZBIORCZE_OKUCIA.pdf/.xlsx
set "OUT=%~dp1wyniki"
%PY% "%HERE%paczka2bom.py" %*
if errorlevel 1 (
  echo.
  echo !!! BYL BLAD przy ktorejs paczce - zrob zrzut ekranu albo wyslij plik BLAD_*.txt z folderu wyniki
) else (
  echo.
  echo Wyniki: %OUT%
)
if exist "%OUT%" start "" explorer "%OUT%"
echo.
pause
