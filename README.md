# Auto Post Facebook Group (versi aplikasi Mac)

## Menjalankan
1. Pastikan Google Chrome terpasang dan Python 3 tersedia (python.org, agar Tkinter ikut terpasang).
2. Klik kanan `run_mac.command` > Open (sekali, karena macOS meminta konfirmasi). Install otomatis saat pertama kali.
3. Klik **Buat Sesi Login**, login manual di browser, lalu klik OK.
4. Isi teks postingan, komentar penjelasan (opsional), foto (opsional) dan daftar grup, lalu klik **Mulai**.

Data (cookie, daftar grup, pengaturan) disimpan di folder `~/AutoPostFB`. Jangan bagikan file cookie `.json`.

Catatan versi Playwright: versi dipin di `requirements.txt` (1.56.0) karena Playwright yang lebih baru membutuhkan macOS 14+ dan gagal di macOS lama dengan error `dyld: Symbol not found: __libcpp_verbose_abort`. Jangan memasang Playwright versi terbaru secara manual di macOS lama.

## Banyak akun (sesi login)
1. Buat sesi satu per satu: isi nama file `akun1.json`, klik **Buat Sesi Login**, login akun pertama. Ulangi dengan nama `akun2.json` untuk akun kedua, `akun3.json` untuk akun ketiga, dan seterusnya.
2. Saat mau posting dengan semua akun sekaligus, isi kolom nama file sesi dengan daftar dipisah koma, misalnya `akun1.json, akun2.json, akun3.json`, lalu klik **Mulai**.
3. Aplikasi menjalankan akun satu per satu secara berurutan: akun pertama posting ke grupnya, lalu akun kedua ke grupnya, lalu akun ketiga. Setiap akun harus sudah menjadi anggota grup tujuannya.
4. Bila tiap akun mengikuti grup yang berbeda, beri judul nama file sesi di daftar grup:

   ```text
   [akun1.json]
   https://www.facebook.com/groups/111/
   https://www.facebook.com/share/g/AAA/
   [akun2.json]
   https://www.facebook.com/groups/222/
   [akun3.json]
   https://www.facebook.com/groups/333/
   ```

   Tanpa judul, daftar grup yang sama dipakai semua akun.

## Membuat AutoPostFB.app
Jalankan `./build_mac.sh` di Mac. Hasilnya di `dist/AutoPostFB.app`.

## Menemukan grup otomatis
Di GUI ada bagian **Temukan grup otomatis**:

- **Ambil grup yang diikuti tiap akun** — aplikasi membuka halaman grup yang
  diikuti tiap akun (`akun1.json`, `akun2.json`, `akun3.json`), mengumpulkan
  link-nya, dan menggabungkannya ke daftar grup di bawah judul akun masing-masing
  tanpa duplikat. Grup ini siap diposting dengan tombol **Mulai**.
- **Cari grup** dari kata kunci — aplikasi mengumpulkan kandidat grup dari
  pencarian Facebook dan menambahkannya ke daftar akun pertama. Aplikasi
  **tidak** mengklik Gabung: gabung grupnya manual dulu (banyak grup punya
  pertanyaan/aturan), dan grup yang belum diikuti akan dilewati saat posting.

Hasil penemuan tampil sebagai **nama grup** di daftar, terurut A-Z, dalam
format `Nama Grup | link` (link tetap disimpan di baris yang sama karena
posting membutuhkannya). Tinggal hapus baris grup yang tidak mau dipostingi.
Untuk link yang ditempel manual, klik **Ubah link jadi nama grup**: aplikasi
mengunjungi tiap grup memakai sesi akunnya dan mengganti tampilannya menjadi
nama grup.

Di VPS, API yang sama tersedia di `POST /api/discover` dengan body
`{"account": "akun1.json", "mode": "joined"}` atau
`{"account": "akun1.json", "mode": "search", "keyword": "jual beli motor"}`.

## Posting anonim
Secara bawaan aplikasi **mengutamakan posting anonim**: bila grup menyediakan
tombol/switch "Posting anonim" (atau "Anonymous post"), mode itu diaktifkan
sebelum teks diisi. Bila grup tidak menyediakannya, aplikasi lanjut posting
biasa dan mencatatnya di Log. Centang **Wajib anonim** di GUI/dashboard bila
grup tanpa opsi anonim harus dilewati. Komentar otomatis tetap dikirim
pada postingan anonim, dan aplikasi mencoba mengaktifkan komentar anonim
bila Facebook menawarkannya di postingan tersebut. Perhatikan: postingan anonim
sering menunggu persetujuan admin grup, dan admin tetap bisa melihat identitas
pengirimnya.

## Online di VPS 24 jam (dashboard HP + API untuk Muse)
Lihat [DEPLOY_VPS.md](DEPLOY_VPS.md): dashboard web berpassword di belakang
HTTPS (Caddy), upload sesi `akun1.json`/`akun2.json`/`akun3.json`, daftar grup
per akun, dan API `/api/run`, `/api/status`, `/api/stop` dengan API key.

## Mode terminal (lama)
`python main.py` tetap bisa dipakai dengan mengedit konfigurasi di bagian atas `main.py`.

## Tampilan aplikasi (Mac)

Aplikasi desktop memakai tema biru dengan background hitam dan susunan
C: Akun + Pengaturan di atas, Konten, **Grup Tujuan lebar penuh**,
Komentar pending, lalu Log. Di dalam Grup Tujuan ada tab per akun
(`akun1.json`, `akun2.json`, dst.) plus tab Semua akun dan kotak cari
nama grup. Grup dipilih dengan **centang**: hanya grup tercentang yang
dipostingi, status centang tersimpan di pengaturan, dan grup baru hasil
"Ambil grup yang diikuti" tampil **belum tercentang** agar tidak ikut
terposting sebelum dipilah. Ada tombol Centang semua / Hilangkan
centang per tab dan tambah link grup manual (langsung tercentang).
Daftar grup lama dari pengaturan versi sebelumnya otomatis berpindah
menjadi daftar centang dalam keadaan tercentang.

## Komentar pending (menunggu persetujuan admin)

Bila postingan terkirim tetapi belum muncul karena menunggu persetujuan
admin grup, komentar otomatis tidak dilewatkan selamanya: aplikasi
mencatatnya ke antrean `pending_comments.json` di folder data. Antrean
dicek otomatis setiap batch dijalankan (sebelum posting baru) dan bisa
dicek manual lewat tombol **Cek komentar pending** di GUI. Postingan
yang sudah disetujui langsung dikomentari satu kali lalu catatannya
dihapus; pengaman waktu posting dan pemeriksaan komentar yang sama
mencegah komentar menempel ke postingan lama atau terkirim dobel,
walaupun teks postingan selalu sama. Catatan yang lebih dari 3 hari
dibuang otomatis. Daftar pending tampil di GUI dan bisa dihapus per
item atau semuanya. Pada postingan anonim, komentar anonim dicoba
dulu bila Facebook menawarkannya; bila tidak ada, komentar tetap
dikirim dengan nama akun asli.

