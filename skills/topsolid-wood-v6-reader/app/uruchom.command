#!/bin/bash
# Wersja na Maca. Dwuklik: przerabia wszystkie paczki (zip albo folder z toc.dat) leżące
# obok tego pliku oraz w folderze ../paczki. Wyniki trafiają do folderu "wyniki" obok każdej paczki.
cd "$(dirname "$0")"
HERE="$(pwd)"
if ! command -v python3 >/dev/null 2>&1; then
  echo "Brak Pythona. Zainstaluj go z python.org (Downloads -> macOS) i uruchom ponownie."
  open "https://www.python.org/downloads/macos/"
  read -p "Enter zamyka okno..."; exit 1
fi
python3 -c "import numpy, openpyxl, reportlab, PIL" 2>/dev/null || python3 -m pip install --user numpy openpyxl reportlab pillow
LISTA=()
if [ $# -gt 0 ]; then
  LISTA=("$@")
else
  for d in "$HERE" "$HERE/../paczki"; do
    [ -d "$d" ] || continue
    for p in "$d"/*; do
      case "$p" in
        *.zip) LISTA+=("$p");;
        *) [ -d "$p" ] && [ -n "$(find "$p" -maxdepth 4 -name toc.dat -print -quit)" ] && LISTA+=("$p");;
      esac
    done
  done
fi
if [ ${#LISTA[@]} -eq 0 ]; then
  echo "Nie znalazłem paczek. Włóż zip (albo folder z toc.dat) obok uruchom.command albo do folderu paczki."
  read -p "Enter zamyka okno..."; exit 1
fi
for p in "${LISTA[@]}"; do
  [ "$(basename "$p")" = "paczka2bom.zip" ] && continue
  OUT="$(cd "$(dirname "$p")" && pwd)/wyniki"
  echo; echo "=== $(basename "$p")"
  if python3 "$HERE/paczka2bom.py" "$p" --out "$OUT"; then echo "Wyniki: $OUT"; open "$OUT"
  else echo "!!! BŁĄD przy $(basename "$p") - zrób zrzut ekranu albo wyślij $OUT/BLAD.txt"; fi
done
echo; read -p "Gotowe. Enter zamyka okno..."
