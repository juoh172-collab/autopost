#!/bin/bash
# Klik dua kali file ini untuk menjalankan aplikasi (pertama kali akan install otomatis)
cd "$(dirname "$0")"
if [ ! -d venv ]; then
  python3 -m venv venv
  source venv/bin/activate
  pip install --upgrade pip playwright
else
  source venv/bin/activate
fi
python gui.py
