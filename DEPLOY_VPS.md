# Menjalankan autopost di VPS 24 jam

Panduan ini membuat dashboard autopost yang bisa dibuka dari HP dan
dipanggil Muse (mis. lewat WhatsApp) lewat API. Aplikasi berjalan di VPS
dengan Chromium headless; Mac tidak perlu menyala.

> **Peringatan penting**
> - File sesi (`akun1.json` dst.) berisi cookie login Facebook. Siapa pun yang
>   memegangnya bisa masuk ke akunmu. Jangan pernah meng-commit-nya ke GitHub
>   atau membagikannya.
> - Facebook melihat login dari IP VPS (datacenter, mungkin negara lain).
>   Ini bisa memicu checkpoint/verifikasi atau sesi mati. Pilih region VPS
>   sedekat mungkin (Jakarta/Singapura) dan jangan posting terlalu agresif.
> - Dashboard wajib HTTPS + password panjang. Jangan membuka port aplikasi
>   langsung ke internet tanpa Caddy/HTTPS.

## 1. Siapkan VPS dan domain

1. Sewa VPS Ubuntu 24.04, RAM minimal 2 GB (4 GB lebih nyaman untuk
   Chromium), region Jakarta atau Singapura.
2. Siapkan domain/subdomain, misalnya `autopost.namadomain.com`, lalu buat
   record DNS **A** yang mengarah ke IP VPS. Tunggu sampai DNS menyebar.
3. Catat IP VPS, username (biasanya `root` atau `ubuntu`), dan password/SSH
   key dari penyedia VPS.

## 2. Masuk ke VPS dan pasang Docker

Dari Terminal di Mac:

```bash
ssh root@IP-VPS-KAMU
```

Lalu di dalam VPS:

```bash
curl -fsSL https://get.docker.com | sh
docker --version
docker compose version
```

## 3. Ambil kode dan atur rahasia

```bash
git clone https://github.com/juoh172-collab/autopost.git
cd autopost
cp .env.example .env
nano .env
```

Isi `.env`:

- `AUTOPOST_DOMAIN` — domainmu, contoh `autopost.namadomain.com`
- `AUTOPOST_PASSWORD` — password dashboard, buat panjang dan unik
- `AUTOPOST_API_KEY` — kunci acak untuk Muse. Buat dengan `openssl rand -hex 32`
- `AUTOPOST_SECRET` — kunci acak lain, juga dari `openssl rand -hex 32`

Simpan di nano dengan **Ctrl+O**, Enter, lalu **Ctrl+X**. Kemudian kunci
izin file-nya:

```bash
chmod 600 .env
```

## 4. Jalankan

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f
```

Build pertama memakan waktu beberapa menit karena mengunduh Chromium.
Tekan **Ctrl+C** untuk keluar dari tampilan log (aplikasi tetap jalan).

Buka `https://autopost.namadomain.com` di browser HP. Sertifikat HTTPS
dibuat otomatis oleh Caddy. Login dengan `AUTOPOST_PASSWORD`.

## 5. Upload sesi login

File sesi ada di Mac pada folder `~/AutoPostFB` (`akun1.json`,
`akun2.json`, `akun3.json`). Di dashboard, bagian **Sesi login di server**,
upload satu per satu. Pastikan ketiganya muncul di daftar.

## 6. Uji posting pertama

1. Isi teks postingan.
2. Kolom nama file sesi: `akun1.json, akun2.json, akun3.json`
3. Daftar grup diberi judul per akun, satu grup dulu per akun:

   ```text
   [akun1.json]
   https://www.facebook.com/share/g/CONTOH1/
   [akun2.json]
   https://www.facebook.com/share/g/CONTOH2/
   [akun3.json]
   https://www.facebook.com/share/g/CONTOH3/
   ```

4. Pastikan **Ulangi terus** tidak dicentang, klik **▶ Mulai**, dan pantau
   Log. Akun berjalan berurutan: akun1 ke grupnya, lalu akun2, lalu akun3.

Bila Log menulis cookie mati/checkpoint, sesi dari IP VPS ditolak Facebook;
buat sesi baru di Mac lalu upload ulang, dan pertimbangkan region VPS yang
lebih dekat.

## 7. API untuk Muse

Semua endpoint butuh header `Authorization: Bearer <AUTOPOST_API_KEY>`.

```bash
# Status + log
curl -H "Authorization: Bearer KUNCI-API" https://autopost.namadomain.com/api/status

# Mulai posting
curl -X POST https://autopost.namadomain.com/api/run \
  -H "Authorization: Bearer KUNCI-API" \
  -H "Content-Type: application/json" \
  -d '{
    "post": "Teks postingan",
    "comment": "",
    "accounts": ["akun1.json", "akun2.json", "akun3.json"],
    "groups": {
      "akun1.json": ["https://www.facebook.com/share/g/CONTOH1/"],
      "akun2.json": ["https://www.facebook.com/share/g/CONTOH2/"],
      "akun3.json": ["https://www.facebook.com/share/g/CONTOH3/"]
    },
    "delay_min": 30,
    "delay_max": 60,
    "batch_delay": 900,
    "loop": false
  }'

# Berhenti
curl -X POST -H "Authorization: Bearer KUNCI-API" https://autopost.namadomain.com/api/stop
```

Berikan alamat dashboard dan API key ke Muse lewat jalur aman yang Muse
minta (bukan ditempel di grup/chat publik), supaya Muse bisa memanggil API
ini saat kamu chat dari WhatsApp.

## 8. Update dan perawatan

```bash
cd autopost
git pull
docker compose up -d --build
```

Data (sesi, pengaturan, upload) tersimpan di volume Docker `autopost-data`
dan tidak hilang saat update. Backup volume itu secara berkala, dan perlakukan
backup-nya seperti password.

Matikan aplikasi: `docker compose down` (data tetap ada).
