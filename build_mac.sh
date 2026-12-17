#!/bin/bash
# Membuat AutoPostFB.app di folder dist/ (jalankan di Mac)
set -e
cd "$(dirname "$0")"
if [ ! -d venv ]; then
  python3 -m venv venv
fi
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt pyinstaller
pyinstaller --windowed --noconfirm --name AutoPostFB --collect-all playwright gui.py
echo "Selesai. Aplikasi ada di dist/AutoPostFB.app"
