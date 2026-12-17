#!/bin/bash
# Membuat AutoPostFB.app di folder dist/ (jalankan di Mac)
cd "$(dirname "$0")"
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip playwright pyinstaller
pyinstaller --windowed --noconfirm --name AutoPostFB --collect-all playwright gui.py
echo "Selesai. Aplikasi ada di dist/AutoPostFB.app"
