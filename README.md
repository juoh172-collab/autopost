# Auto Post Facebook Group (versi aplikasi Mac)

## Menjalankan
1. Pastikan Google Chrome terpasang dan Python 3 tersedia (python.org, agar Tkinter ikut terpasang).
2. Klik kanan `run_mac.command` > Open (sekali, karena macOS meminta konfirmasi). Install otomatis saat pertama kali.
3. Klik **Buat Sesi Login**, login manual di browser, lalu klik OK.
4. Isi teks postingan, komentar penjelasan (opsional), foto (opsional) dan daftar grup, lalu klik **Mulai**.

Data (cookie, daftar grup, pengaturan) disimpan di folder `~/AutoPostFB`. Jangan bagikan file cookie `.json`.

Catatan versi Playwright: versi dipin di `requirements.txt` (1.56.0) karena Playwright yang lebih baru membutuhkan macOS 14+ dan gagal di macOS lama dengan error `dyld: Symbol not found: __libcpp_verbose_abort`. Jangan memasang Playwright versi terbaru secara manual di macOS lama.

## Membuat AutoPostFB.app
Jalankan `./build_mac.sh` di Mac. Hasilnya di `dist/AutoPostFB.app`.

## Mode terminal (lama)
`python main.py` tetap bisa dipakai dengan mengedit konfigurasi di bagian atas `main.py`.
