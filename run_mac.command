#!/bin/bash
# Klik dua kali file ini untuk menjalankan aplikasi (pertama kali akan install otomatis)
set -e
cd "$(dirname "$0")"
if [ ! -d venv ]; then
  python3 -m venv venv
  source venv/bin/activate
  pip install --upgrade pip
else
  source venv/bin/activate
fi
# Selalu pastikan versi Playwright sesuai requirements.txt (dipin untuk
# macOS lama). Kalau sudah cocok, pip langsung selesai tanpa download.
pip install -r requirements.txt
python gui.py
