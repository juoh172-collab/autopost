import json
import time
import os
import re
from playwright.sync_api import sync_playwright
from datetime import datetime
import math
import random
import threading

STOP = threading.Event()   # diset oleh GUI untuk menghentikan bot


def wait(seconds):
    """Tidur yang bisa diputus ketika tombol Berhenti ditekan."""
    if not math.isfinite(seconds) or seconds <= 0:
        return
    end = time.time() + seconds
    while time.time() < end and not STOP.is_set():
        time.sleep(min(0.5, max(0, end - time.time())))


def safe_session_filename(name):
    """Normalisasi nama file sesi: hanya nama file .json sederhana, tanpa path."""
    name = str(name or "").strip()
    if not name:
        raise ValueError("Nama file sesi kosong.")
    if os.path.basename(name) != name or name in (".", ".."):
        raise ValueError("Nama file sesi tidak boleh mengandung path.")
    if not name.endswith(".json"):
        name += ".json"
    if not re.fullmatch(r"[A-Za-z0-9._-]+\.json", name) or name.startswith("."):
        raise ValueError("Nama file sesi hanya boleh berisi huruf, angka, titik, strip, dan underscore.")
    return name


def parse_session_filenames(text):
    """Parse daftar nama file sesi yang dipisah koma/titik koma/baris baru.

    Contoh: "akun1.json, akun2.json, akun3.json" -> tiga nama file.
    Duplikat dibuang, urutan dipertahankan.
    """
    names, seen = [], set()
    for part in re.split(r"[,;\n]+", str(text or "")):
        part = part.strip()
        if not part:
            continue
        name = safe_session_filename(part)
        if name not in seen:
            seen.add(name)
            names.append(name)
    if not names:
        raise ValueError("Nama file sesi kosong.")
    return names


def parse_group_line(line):
    """Parse satu baris daftar grup menjadi {name, url}.

    Menerima link polos maupun format berlabel "Nama Grup | <link>".
    Nama hanya label tampilan agar mudah memilah; posting memakai link-nya.
    """
    line = str(line or "").strip()
    if "|" in line:
        name, _, rest = line.rpartition("|")
        if parse_group_target(rest.strip()):
            return {"name": name.strip(), "url": rest.strip()}
    return {"name": "", "url": line}


def format_group_line(entry):
    """Satu baris daftar grup: 'Nama Grup | link' atau link polos."""
    if isinstance(entry, dict):
        name = str(entry.get("name") or "").strip().replace("|", "-")
        url = str(entry.get("url") or "").strip()
    else:
        name, url = "", str(entry or "").strip()
    return f"{name} | {url}" if name and url else url


def parse_named_groups_by_account(text, accounts):
    """Seperti parse_groups_by_account, tetapi tiap grup {name, url}."""
    raw = _parse_group_sections(text, accounts)
    return {account: [parse_group_line(line) for line in lines]
            for account, lines in raw.items()}


def format_groups_text(sections, accounts):
    """Tulis daftar grup per akun, terurut nama grup agar mudah dipilah."""
    lines = []
    for account in accounts:
        lines.append(f"[{account}]")
        entries = sorted(sections.get(account, []),
                         key=lambda e: (format_group_line(e).lower()))
        lines.extend(format_group_line(e) for e in entries)
    return "\n".join(lines) + "\n"


def _parse_group_sections(text, accounts):
    """Parse daftar grup per akun dari teks GUI.

    Format per akun memakai judul dalam kurung siku:
        [akun1.json]
        https://www.facebook.com/groups/111/
        [akun2.json]
        https://www.facebook.com/share/g/XYZ/

    Tanpa judul sama sekali, daftar yang sama dipakai semua akun
    (perilaku lama). Mengembalikan dict {nama_file_sesi: [link, ...]}.
    """
    sections = {}
    current = None
    shared = []
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        header = re.match(r"^\[\s*([^\]]+)\]\s*$", line)
        if header:
            current = safe_session_filename(header.group(1).strip())
            if current not in accounts:
                raise ValueError(
                    f"Judul [{current}] tidak ada di daftar nama file sesi. "
                    "Samakan ejaannya dengan kolom nama file sesi.")
            sections.setdefault(current, [])
            continue
        if current is None:
            shared.append(line)
        else:
            sections[current].append(line)
    if not sections:
        return {account: list(shared) for account in accounts}
    if shared:
        raise ValueError(
            "Ada link grup di atas judul [akun...] pertama. "
            "Pindahkan link itu ke bawah judul akunnya.")
    missing = [a for a in accounts if a not in sections]
    if missing:
        raise ValueError(
            "Belum ada daftar grup untuk: " + ", ".join(missing) +
            ". Tambahkan judul [" + missing[0] + "] beserta link grupnya.")
    empty = [a for a in accounts if not sections[a]]
    if empty:
        raise ValueError("Daftar grup kosong untuk: " + ", ".join(empty) + ".")
    return sections


def parse_groups_by_account(text, accounts):
    """Daftar link grup per akun (label nama grup dibuang)."""
    raw = _parse_group_sections(text, accounts)
    return {account: [parse_group_line(line)["url"] for line in lines]
            for account, lines in raw.items()}


def validate_delays(dmin, dmax, batch):
    """Kembalikan pesan error bila jeda tidak aman, atau None bila valid."""
    try:
        values = [float(dmin), float(dmax), float(batch)]
    except (TypeError, ValueError):
        return "Nilai jeda harus berupa angka."
    if not all(math.isfinite(v) for v in values):
        return "Nilai jeda harus berupa angka berhingga."
    dmin, dmax, batch = values
    if dmin < 5 or dmax < dmin:
        return "Jeda minimal 5 detik dan batas atas harus >= batas bawah."
    if batch < 5:
        return "Jeda putaran minimal 5 detik."
    return None


def extract_group_id(raw_url):
    """Ambil ID/slug grup dari URL atau ID mentah; kembalikan '' bila tidak valid."""
    if not isinstance(raw_url, str):
        return ""
    raw_url = raw_url.strip()
    if not raw_url:
        return ""
    match = re.search(r"groups/([A-Za-z0-9._-]+)", raw_url)
    if match:
        return match.group(1)
    if "facebook.com" in raw_url:
        return ""
    # ID/slug mentah: buang query/fragment dan slash di ujung.
    candidate = raw_url.split("?")[0].split("#")[0].strip("/")
    return candidate if re.fullmatch(r"[A-Za-z0-9._-]+", candidate) else ""


def parse_group_target(raw_url):
    """Kembalikan dict {url, username} untuk link grup, atau None bila tidak valid.

    Mendukung link biasa (facebook.com/groups/<id>) dan link share
    (facebook.com/share/g/<kode>). Link share adalah link pendek yang
    me-redirect ke halaman grup, jadi URL-nya dipakai apa adanya dan
    browser yang mengikuti redirect-nya.
    """
    if not isinstance(raw_url, str):
        return None
    raw = raw_url.strip()
    share = re.search(r"facebook\.com/share/g/([A-Za-z0-9]+)", raw)
    if share:
        code = share.group(1)
        return {"url": f"https://www.facebook.com/share/g/{code}/", "username": f"share:{code}"}
    group_id = extract_group_id(raw)
    if not group_id:
        return None
    return {"url": f"https://www.facebook.com/groups/{group_id}/", "username": group_id}


def normalize_groups(groups):
    """Validasi daftar grup, terima dict/str, dan buang duplikat."""
    if not isinstance(groups, list):
        raise ValueError("groups.json harus berisi list.")
    normalized, seen = [], set()
    for entry in groups:
        if isinstance(entry, str):
            raw = entry
        elif isinstance(entry, dict):
            raw = entry.get("username") or entry.get("url") or ""
        else:
            print(f"[-] Entri grup tidak valid, dilewati: {entry!r}")
            continue
        target = parse_group_target(raw)
        if not target:
            print(f"[-] Link grup tidak valid, dilewati: {raw!r}")
            continue
        if target["username"] in seen:
            print(f"[-] Grup duplikat, dilewati: {target['username']}")
            continue
        seen.add(target["username"])
        normalized.append(target)
    return normalized


# ================= KONFIGURASI =================
CREATE_SESSION = False
ACCOUNTS_LIST = ["akun1.json", #"akun2.json"
] 
GROUPS_FILE = "groups.json"
IMAGE_FILENAMES = ["foto1.jpg", "foto2.jpg"] 

now = datetime.now()
POST_CONTENT = """
ISI_TEKS_POSTINGAN_DI_SINI
"""

# Komentar penjelasan di postingan milik sendiri (1 komentar per postingan)
AUTO_COMMENT_OWN_POST = True
COMMENT_CONTENT = "ISI_KOMENTAR_PENJELASAN_DI_SINI"
# ===============================================
# Tambahan konfigurasi
LOOP_POSTING = True                # Jika True, akan ulang terus setelah menyelesaikan semua grup
BATCH_DELAY_SECONDS = 120         # Jeda setelah selesai semua grup (default 2 menit)
PER_POST_DELAY_RANGE = (10, 25)   # Jeda acak antar post per grup (detik)
AUTO_ADD_GROUPS = False           # Jika True, ambil grup dari halaman akun dan tambahkan ke groups.json
PREFER_ANONYMOUS = True           # Utamakan posting anonim bila grup menyediakannya
REQUIRE_ANONYMOUS = False         # Jika True, grup tanpa opsi anonim dilewati (tidak posting biasa)
SUGGESTED_SAFE_MINUTES = 15      # Rekomendasi aman (estimasi), gunakan 15-30 menit untuk mengurangi risiko
# ===============================================

ANONYMOUS_LABEL_RE = re.compile(
    r"anonim|anonymous|post anonymously|posting secara anonim", re.IGNORECASE)


def is_anonymous_label(text):
    """True bila teks label/tombol menunjukkan opsi posting anonim."""
    return bool(ANONYMOUS_LABEL_RE.search(str(text or "")))



RESERVED_GROUP_SLUGS = {
    "feed", "discover", "joins", "create", "search", "categories",
    "notifications", "settings", "invite", "members", "events",
}


def extract_group_links(html):
    """Ekstrak link grup unik dari HTML halaman Facebook.

    Mengembalikan daftar URL kanonis https://www.facebook.com/groups/<id>/
    untuk ID numerik maupun slug, tanpa halaman sistem grup.
    """
    found, seen = [], set()
    for slug in re.findall(r"(?:facebook\.com)?/groups/([A-Za-z0-9._-]+)", str(html or "")):
        slug = slug.strip(".")
        if not slug or slug.lower() in RESERVED_GROUP_SLUGS:
            continue
        key = slug.lower()
        if key in seen:
            continue
        seen.add(key)
        found.append(f"https://www.facebook.com/groups/{slug}/")
    return found


def clean_discovered_name(name):
    """Buang keterangan aktivitas dari nama grup hasil penemuan.

    Tautan grup di halaman Facebook sering berbunyi
    "Jual Beli iPhone Ciamis Terakhir aktif beberapa detik yang lalu";
    yang dibutuhkan hanya nama grupnya.
    """
    name = " ".join(str(name or "").split())
    name = re.split(
        r"\s+(?:Terakhir aktif|Last active|Aktif terakhir)\b",
        name, flags=re.I)[0]
    name = re.split(r"\s+[·•]\s+", name)[0]
    name = re.sub(
        r"\s+\d[\d.,]*\s*(?:rb|ribu|jt|juta|k|m)?\s+"
        r"(?:anggota|members?)\b.*$",
        "", name, flags=re.I)
    return name.strip(" -–—·•")


GENERIC_GROUP_LABELS = {
    "lihat grup", "view group", "grup", "groups", "gabung", "join",
    "anggota", "members", "publik", "public", "privat", "private",
}


def extract_group_entries(html):
    """Ekstrak [{name, url}] grup dari HTML, nama dari teks tautannya."""
    import html as html_module
    entries, seen = [], {}
    anchor_re = re.compile(
        r'<a\b[^>]*href="([^"]*/groups/([A-Za-z0-9._-]+)[^"]*)"[^>]*>(.*?)</a>',
        re.I | re.S)
    for _href, slug, inner in anchor_re.findall(str(html or "")):
        slug = slug.strip(".")
        if not slug or slug.lower() in RESERVED_GROUP_SLUGS:
            continue
        text = re.sub(r"<[^>]+>", " ", inner)
        name = " ".join(html_module.unescape(text).split())
        name = clean_discovered_name(name)
        if name.lower() in GENERIC_GROUP_LABELS or len(name) < 3:
            name = ""
        url = f"https://www.facebook.com/groups/{slug}/"
        key = slug.lower()
        if key in seen:
            if name and len(name) > len(seen[key]["name"]):
                seen[key]["name"] = name
            continue
        entry = {"name": name, "url": url}
        seen[key] = entry
        entries.append(entry)
    for url in extract_group_links(html):
        slug = url.rstrip("/").rsplit("/", 1)[-1].lower()
        if slug not in seen:
            entry = {"name": "", "url": url}
            seen[slug] = entry
            entries.append(entry)
    return entries


def merge_groups_text(existing_text, account, entries, accounts):
    """Gabungkan grup hasil penemuan ({name,url} atau link) ke teks per akun."""
    # Parse longgar: bagian akun lain boleh masih kosong saat penemuan
    # berjalan berurutan. Parser ketat untuk posting menolak bagian kosong,
    # dan memakainya di sini menghapus grup akun yang sudah ditemukan.
    sections = {name: [] for name in accounts}
    current = None
    for raw_line in str(existing_text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        header = re.match(r"^\[\s*([^\]]+)\]\s*$", line)
        if header:
            try:
                name = safe_session_filename(header.group(1).strip())
            except ValueError:
                current = None
                continue
            current = name if name in sections else None
            continue
        entry = parse_group_line(line)
        if parse_group_target(entry["url"]):
            sections[current or account].append(entry)
    for section_entries in sections.values():
        for section_entry in section_entries:
            section_entry["name"] = clean_discovered_name(section_entry.get("name"))
    current = sections.setdefault(account, [])
    by_key = {}
    for entry in current:
        target = parse_group_target(entry["url"])
        if target:
            by_key[target["username"]] = entry
    added = 0
    for item in entries:
        if isinstance(item, dict):
            name = clean_discovered_name(item.get("name"))
            url = item.get("url") or ""
        else:
            name, url = "", item
        target = parse_group_target(url)
        if not target:
            continue
        existing = by_key.get(target["username"])
        if existing is None:
            entry = {"name": name, "url": target["url"]}
            current.append(entry)
            by_key[target["username"]] = entry
            added += 1
        elif name:
            # Nama bersih menggantikan label lama yang masih mengandung
            # keterangan "Terakhir aktif ...".
            existing["name"] = name
    return format_groups_text(sections, accounts), added


def facebook_bases():
    """Alamat Facebook yang dicoba berurutan.

    Bawaan www lalu web: sebagian jaringan/ISP memutus salah satu subdomain
    (net::ERR_CONNECTION_CLOSED) padahal yang lain bisa dibuka. Bisa dipaksa
    lewat env AUTOPOST_FACEBOOK_BASE=https://www.facebook.com
    """
    forced = os.environ.get("AUTOPOST_FACEBOOK_BASE", "").strip().rstrip("/")
    if forced:
        return [forced]
    return ["https://www.facebook.com", "https://web.facebook.com"]


PHOTO_LABEL_RE = re.compile(
    r"foto|photo|gambar|image|media|video", re.I)


ANONYMOUS_INTRO_RE = re.compile(
    r"buat postingan anonim|create anonymous post|posting anonim|"
    r"post anonymously|lanjutkan|continue|mulai|get started", re.I)


def is_anonymous_intro_label(text):
    """Tombol pembuka composer asli dari dialog pengantar anonim."""
    return bool(ANONYMOUS_INTRO_RE.search(str(text or "")))


COMPOSER_DIALOG_RE = re.compile(
    r"buat postingan|create post|komposer|composer|postingan anonim|"
    r"anonymous post", re.I)
NON_COMPOSER_DIALOG_RE = re.compile(
    r"notifikasi|notifications|messenger|chat", re.I)


def is_composer_dialog_label(text):
    """Label dialog composer, bukan panel notifikasi/messenger."""
    label = str(text or "")
    return bool(COMPOSER_DIALOG_RE.search(label)) and not bool(
        NON_COMPOSER_DIALOG_RE.search(label))


def is_photo_label(text):
    """True bila label tombol composer adalah tombol tambah foto/video."""
    return bool(PHOTO_LABEL_RE.search(str(text or "")))


class FacebookGroupSpam:
    def __init__(self) -> None:
        print("[*] Memulai Playwright...")
        self.playwright = sync_playwright().start()
        try:
            # Di VPS tidak ada layar: AUTOPOST_HEADLESS=1 dan
            # AUTOPOST_BROWSER_CHANNEL dikosongkan agar memakai Chromium
            # bawaan Playwright. Di Mac bawaan tetap Chrome terlihat.
            headless = os.environ.get("AUTOPOST_HEADLESS", "").strip() in ("1", "true", "yes")
            channel = os.environ.get("AUTOPOST_BROWSER_CHANNEL", "chrome").strip()
            launch_kwargs = {
                "headless": headless,
                "args": ['--start-maximized', '--disable-notifications', '--no-sandbox'],
            }
            if channel:
                launch_kwargs["channel"] = channel
            self.browser = self.playwright.chromium.launch(**launch_kwargs)
        except Exception:
            self.playwright.stop()
            raise

    def goto_facebook(self, page, path="/", timeout=60000):
        """Buka halaman Facebook dengan cadangan subdomain dan percobaan ulang."""
        errors = []
        for base in facebook_bases():
            url = base + (path if path.startswith("/") else "/" + path)
            for attempt in (1, 2):
                if STOP.is_set():
                    raise RuntimeError("Dihentikan pengguna.")
                try:
                    page.goto(url, timeout=timeout, wait_until="domcontentloaded")
                    return url
                except Exception as e:
                    errors.append(f"{url} (percobaan {attempt}): {e}")
                    print(f"[-] Gagal membuka {url} (percobaan {attempt}): {e}")
                    wait(3)
        raise RuntimeError(
            "Tidak bisa membuka Facebook dari jaringan ini "
            "(koneksi diputus sebelum halaman termuat). Coba buka "
            "https://www.facebook.com di Chrome biasa; bila juga gagal, "
            "periksa internet/VPN/proxy atau ganti jaringan (mis. hotspot HP). "
            "Detail: " + " | ".join(errors))

    def goto_facebook_url(self, page, url, timeout=60000):
        """Buka URL Facebook lengkap (mis. halaman grup) dengan cadangan subdomain.

        Path/query dipertahankan, host-nya diganti mengikuti facebook_bases(),
        jadi posting dan komentar ikut tertolong bila salah satu subdomain
        diputus jaringan, bukan hanya login/penemuan grup.
        """
        from urllib.parse import urlsplit
        parts = urlsplit(str(url or ""))
        if parts.hostname and parts.hostname.endswith("facebook.com"):
            path = parts.path or "/"
            if parts.query:
                path += "?" + parts.query
            if parts.fragment:
                path += "#" + parts.fragment
            return self.goto_facebook(page, path, timeout=timeout)
        page.goto(url, timeout=timeout, wait_until="domcontentloaded")
        return url

    def close(self):
        print("[*] Menutup browser...")
        try:
            self.browser.close()
        finally:
            self.playwright.stop()

    def run(self):
        try:
            if CREATE_SESSION:
                self.create_new_session()
            else:
                self.run_batch_posting()
        finally:
            self.close()

    def create_new_session(self, filename=None, wait_fn=None):
        context = self.browser.new_context(
            viewport={"width": 1440, "height": 950},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        try:
            page = context.new_page()
            self.goto_facebook(page, "/")

            print("\n" + "="*50)
            print("INSTRUKSI: Login manual -> Sampai masuk BERANDA.")
            if filename is None:
                filename = input("Masukkan nama file (cth: akun1.json): ")
            filename = safe_session_filename(filename)
            if wait_fn:
                wait_fn()
            else:
                input("Tekan ENTER jika sudah login...")

            cookies = context.cookies()
            logged_in = any(c.get("name") == "c_user" and c.get("value") for c in cookies)
            if not logged_in or page.locator("input[name='email']").count() > 0:
                print("[-] Login belum terdeteksi; cookie TIDAK disimpan. Coba lagi setelah masuk Beranda.")
                return False

            # Tulis atomik dengan izin 0600: cookie setara kredensial login.
            tmp_name = filename + ".tmp"
            fd = os.open(tmp_name, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                with os.fdopen(fd, "w") as f:
                    json.dump(cookies, f)
                os.chmod(tmp_name, 0o600)
                os.replace(tmp_name, filename)
            except Exception:
                try:
                    os.remove(tmp_name)
                except OSError:
                    pass
                raise
            print(f"[+] Cookie disimpan: {filename}")
            return True
        finally:
            context.close()

    def run_batch_posting(self):
        error = validate_delays(PER_POST_DELAY_RANGE[0], PER_POST_DELAY_RANGE[1], BATCH_DELAY_SECONDS)
        if error:
            print(f"[-] Konfigurasi jeda tidak valid: {error}")
            return
        if not os.path.exists(GROUPS_FILE):
            print("[-] File groups.json tidak ditemukan!")
            return

        try:
            with open(GROUPS_FILE, 'r', encoding='utf-8') as f:
                raw_groups = json.load(f)
        except Exception as e:
            print(f"[-] groups.json tidak valid: {e}")
            return
        # groups.json bisa berupa daftar (sama untuk semua akun) atau
        # dict {nama_file_sesi: daftar} untuk grup berbeda per akun.
        if isinstance(raw_groups, dict):
            groups_by_account = {
                safe_session_filename(name): normalize_groups(items)
                for name, items in raw_groups.items()
            }
            groups = []
        else:
            groups_by_account = None
            groups = normalize_groups(raw_groups)
        if groups_by_account is not None:
            if not any(groups_by_account.values()):
                print("[-] Daftar grup kosong; tidak ada yang dikerjakan.")
                return
        elif not groups:
            print("[-] Daftar grup kosong; tidak ada yang dikerjakan.")
            return

        # Cek Foto: beri peringatan, jangan diam-diam posting tanpa foto.
        valid_image_paths = []
        script_dir = os.path.dirname(os.path.abspath(__file__))
        for img in IMAGE_FILENAMES or []:
            full_path = os.path.join(script_dir, img)
            if os.path.exists(full_path):
                valid_image_paths.append(full_path)
            else:
                print(f"[-] Foto tidak ditemukan, dilewati: {img}")
        if IMAGE_FILENAMES and not valid_image_paths:
            print("[-] Semua foto tidak ditemukan; posting dibatalkan agar tidak terkirim tanpa foto.")
            return

        dead_accounts = set()
        try:
            while not STOP.is_set():
                any_account_ran = False
                for account_file in ACCOUNTS_LIST:
                    if STOP.is_set():
                        break
                    if account_file in dead_accounts:
                        continue
                    print(f"\n🚀 AKUN: {account_file}")
                    if groups_by_account is not None:
                        account_groups = groups_by_account.get(
                            os.path.basename(account_file), [])
                        if not account_groups:
                            print("[-] Tidak ada daftar grup untuk akun ini; dilewati.")
                            continue
                    else:
                        account_groups = groups
                    if not os.path.exists(account_file):
                        print(f"[-] File cookie tidak ditemukan: {account_file}")
                        dead_accounts.add(account_file)
                        continue

                    context = self.browser.new_context(
                        viewport={"width": 1440, "height": 950},
                        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                    )
                    try:
                        with open(account_file, "r", encoding='utf-8') as f:
                            context.add_cookies(json.load(f))
                        page = context.new_page()
                        try:
                            self.goto_facebook(page, "/")
                            wait(5)
                        except Exception:
                            print("[-] Gagal memuat beranda. Skip akun.")
                            continue

                        if page.locator("input[name='email']").count() > 0:
                            print("❌ COOKIE MATI. Harap login ulang. Akun ini tidak dicoba lagi.")
                            dead_accounts.add(account_file)
                            continue

                        if AUTO_ADD_GROUPS:
                            try:
                                added = self.add_groups_from_account(page, account_groups)
                                if added:
                                    account_groups[:] = normalize_groups(account_groups)
                                    with open(GROUPS_FILE, 'w', encoding='utf-8') as gf:
                                        json.dump(groups_by_account or account_groups, gf, indent=2)
                                    print(f"[+] Ditambahkan {added} grup ke {GROUPS_FILE}")
                            except Exception as e:
                                print(f"[-] Gagal auto-add grup: {e}")

                        any_account_ran = True
                        self.post_to_groups(page, account_groups, valid_image_paths)
                    except Exception as e:
                        print(f"[-] Error Akun Fatal: {e}")
                    finally:
                        try:
                            context.close()
                        except Exception:
                            pass

                    if STOP.is_set():
                        break
                    # Jeda antar akun hanya bila masih ada akun berikutnya.
                    remaining = [a for a in ACCOUNTS_LIST if a not in dead_accounts]
                    if account_file != (remaining[-1] if remaining else None):
                        wait_short = random.uniform(5, 12)
                        print(f"[*] Menunggu {wait_short:.1f}s sebelum akun berikutnya...")
                        wait(wait_short)

                if STOP.is_set() or not LOOP_POSTING:
                    break
                if not any_account_ran and len(dead_accounts) >= len(ACCOUNTS_LIST):
                    print("[-] Tidak ada akun yang bisa dijalankan; loop dihentikan.")
                    break
                print(f"[*] Selesai semua akun. Menunggu {BATCH_DELAY_SECONDS}s sebelum putaran berikutnya...")
                wait(BATCH_DELAY_SECONDS)
        except KeyboardInterrupt:
            print('\n[!] Dihentikan oleh pengguna (KeyboardInterrupt).')
            return

    @staticmethod
    def _anonymous_already_on(element):
        for attr in ("aria-checked", "aria-pressed"):
            try:
                if element.get_attribute(attr) == "true":
                    return True
            except Exception:
                pass
        return False

    def composer_dialog(self, page):
        """Dialog composer yang terlihat, bukan panel notifikasi.

        Panel notifikasi Facebook juga memakai role='dialog', jadi dialog
        apa pun tidak boleh dianggap kotak tulis. Composer dikenali dari
        labelnya, kotak tulis di dalamnya, atau tombol pengantar anonim.
        """
        dialogs = page.locator("div[role='dialog']")
        try:
            total = dialogs.count()
        except Exception:
            return None
        for i in range(total - 1, -1, -1):
            dialog = dialogs.nth(i)
            try:
                if not dialog.is_visible():
                    continue
                label = dialog.get_attribute("aria-label") or ""
                if NON_COMPOSER_DIALOG_RE.search(label):
                    continue
                if is_composer_dialog_label(label):
                    return dialog
                boxes = dialog.locator(
                    "[contenteditable='true'], [contenteditable=''], "
                    "[role='textbox'], div[data-lexical-editor='true']")
                for j in range(boxes.count()):
                    if boxes.nth(j).is_visible():
                        return dialog
                buttons = dialog.locator("[role='button'], button")
                for j in range(min(buttons.count(), 30)):
                    btn_label = buttons.nth(j).get_attribute("aria-label") or ""
                    if is_anonymous_intro_label(btn_label):
                        return dialog
            except Exception:
                continue
        return None

    def _click_anonymous_candidate(self, candidate):
        """Klik satu kandidat opsi anonim; True bila mode anonim aktif."""
        try:
            if not candidate.is_visible():
                return False
        except Exception:
            return False
        if self._anonymous_already_on(candidate):
            return True
        try:
            candidate.click(timeout=5000)
        except Exception:
            return False
        wait(2)
        # Kadang muncul dialog konfirmasi anonim; setujui bila ada.
        page = candidate.page
        for label in ("Posting anonim", "Post anonymously", "Lanjutkan",
                      "Continue", "Konfirmasi", "Confirm"):
            try:
                btn = page.locator("div[role='dialog']").last.get_by_role(
                    "button", name=re.compile(rf"^{label}$", re.IGNORECASE)).first
                if btn.is_visible():
                    btn.click(timeout=5000)
                    wait(2)
                    break
            except Exception:
                continue
        if self._anonymous_already_on(candidate):
            return True
        # Verifikasi dari teks dialog: identitas berubah jadi anonim.
        try:
            dialog_text = page.locator("div[role='dialog']").last.inner_text(timeout=3000)
        except Exception:
            dialog_text = ""
        return bool(re.search(
            r"peserta anonim|anonymous participant|posting anonim|anonymous post",
            dialog_text, re.IGNORECASE))

    def enable_anonymous_posting(self, page):
        """Aktifkan mode anonim di composer bila grup menyediakannya.

        Mencari switch/checkbox/tombol berlabel anonim di dalam dialog
        composer (Bahasa Indonesia dan Inggris). True bila anonim aktif.
        """
        dialog = self.composer_dialog(page) or page.locator("div[role='dialog']").last
        candidate_groups = []
        for role in ("switch", "checkbox", "radio", "button", "menuitem"):
            candidate_groups.append(dialog.get_by_role(role, name=ANONYMOUS_LABEL_RE))
        candidate_groups.append(dialog.locator(
            "[aria-label*='anonim' i], [aria-label*='anonymous' i]"))
        candidate_groups.append(dialog.get_by_text(ANONYMOUS_LABEL_RE))
        for group in candidate_groups:
            try:
                count = min(group.count(), 10)
            except Exception:
                continue
            for i in range(count):
                if self._click_anonymous_candidate(group.nth(i)):
                    return True
        return False

    def open_anonymous_composer(self, page):
        """Klik tombol posting anonim di halaman grup bila ada.

        Beberapa grup menampilkan tombol 'Posting anonim'/'Anonymous post'
        di area composer sebelum dialog terbuka. True bila dialog terbuka.
        """
        candidates = [
            page.get_by_role("button", name=ANONYMOUS_LABEL_RE),
            page.locator("[aria-label*='anonim' i], [aria-label*='anonymous' i]"),
        ]
        for group in candidates:
            try:
                count = min(group.count(), 10)
            except Exception:
                continue
            for i in range(count):
                candidate = group.nth(i)
                try:
                    if not candidate.is_visible():
                        continue
                    # Jangan klik postingan anonim lama di feed grup:
                    # tombol composer tidak berada di dalam artikel.
                    if candidate.locator("xpath=ancestor::div[@role='article']").count() > 0:
                        continue
                    candidate.click(timeout=5000)
                except Exception:
                    continue
                wait(3)
                if self.composer_dialog(page) is not None:
                    return True
        return False

    def _photo_preview_visible(self, page, before_images):
        """Foto terpasang bila ada tombol hapus foto atau gambar baru di dialog."""
        dialog = self.composer_dialog(page) or page.locator("div[role='dialog']").last
        try:
            if dialog.locator(
                    "[aria-label*='Hapus foto'], [aria-label*='Remove photo'], "
                    "[aria-label*='Hapus lampiran'], [aria-label*='Remove attachment']"
            ).count() > 0:
                return True
            return dialog.locator("img").count() > before_images
        except Exception:
            return False

    def ensure_composer_ready(self, page):
        """Lewati dialog pengantar anonim sampai kotak tulis asli muncul.

        Dialog pertama tombol anonim hanya berisi Tutup / Buat Postingan
        Anonim / Batalkan; composer asli baru terbuka setelah tombol itu
        diklik. Kotak tulis dikenali dari beberapa bentuk selector karena
        Facebook tidak selalu memakai div[contenteditable='true'].
        """
        textbox_selector = (
            "[contenteditable]:not([contenteditable='false']), "
            "[role='textbox'], div[data-lexical-editor='true'], textarea")

        def has_textbox():
            dialog = self.composer_dialog(page)
            if dialog is None:
                return False
            try:
                boxes = dialog.locator(f":is({textbox_selector})")
                for i in range(boxes.count()):
                    if boxes.nth(i).is_visible():
                        return True
            except Exception:
                pass
            return False

        labels_seen = []
        for attempt in range(8):
            if has_textbox():
                return True
            clicked = False
            dialog = self.composer_dialog(page)
            if dialog is None:
                print("\t[-] Dialog yang terbuka bukan composer "
                      "(mungkin panel notifikasi).")
                return False
            candidates = dialog.locator(
                ":is([role='button'], [role='menuitem'], button)")
            try:
                total = candidates.count()
            except Exception:
                total = 0
            for i in range(total):
                candidate = candidates.nth(i)
                try:
                    label = candidate.get_attribute("aria-label") or ""
                    if not label:
                        label = " ".join(candidate.inner_text(timeout=1000).split())
                    if label and label not in labels_seen:
                        labels_seen.append(label)
                    if not is_anonymous_intro_label(label):
                        continue
                    if not candidate.is_visible():
                        continue
                    print(f"\t[*] Dialog pengantar anonim: klik '{label.strip()}'")
                    candidate.click(timeout=5000)
                    clicked = True
                    break
                except Exception:
                    continue
            if not clicked:
                # Composer kadang masih memuat; beri waktu dan klik area
                # placeholder untuk mengaktifkan editornya.
                try:
                    placeholder = dialog.get_by_text(re.compile(
                        r"tulis sesuatu|write something|apa yang anda pikirkan|"
                        r"what's on your mind|buat postingan|create post",
                        re.I)).first
                    if placeholder.is_visible():
                        placeholder.click(timeout=3000)
                except Exception:
                    pass
                wait(2)
                if has_textbox():
                    return True
                if attempt < 7:
                    continue
                print("\t[-] Tombol di dialog: "
                      + (", ".join(labels_seen[:20]) or "(tidak terbaca)"))
                try:
                    text = " ".join(dialog.inner_text(timeout=2000).split())
                    print(f"\t[-] Isi dialog: {text[:300]}")
                except Exception:
                    pass
                try:
                    shot = os.path.join(os.getcwd(), "debug-composer.png")
                    page.screenshot(path=shot)
                    print(f"\t[-] Screenshot diagnosis disimpan: {shot}")
                except Exception:
                    pass
                return False
            wait(3)
        return has_textbox()

    def upload_photos(self, page, image_paths_list):
        """Pasang foto ke composer yang sedang terbuka; True bila terverifikasi.

        Urutan: klik tombol foto di dalam dialog (file chooser), lalu inject
        ke setiap input file di dialog dan halaman. Keberhasilan diverifikasi
        dari pratinjau foto, bukan sekadar tidak error.
        """
        dialog = self.composer_dialog(page) or page.locator("div[role='dialog']").last
        try:
            before_images = dialog.locator("img").count()
        except Exception:
            before_images = 0

        def verify():
            for _ in range(20):
                if self._photo_preview_visible(page, before_images):
                    return True
                wait(0.5)
            return False

        # Cara 1: tombol foto/video di dalam dialog.
        candidates = dialog.locator(
            "[role='button'], [role='menuitem'], button")
        labels = []
        try:
            count = candidates.count()
        except Exception:
            count = 0
        for i in range(count):
            candidate = candidates.nth(i)
            try:
                label = candidate.get_attribute("aria-label") or ""
                if not label:
                    try:
                        label = " ".join(candidate.inner_text(timeout=1000).split())
                    except Exception:
                        label = ""
                labels.append(label)
                if not is_photo_label(label) or not candidate.is_visible():
                    continue
                with page.expect_file_chooser(timeout=5000) as fc_info:
                    candidate.click(timeout=5000)
                fc_info.value.set_files(image_paths_list)
                if verify():
                    print("\t[+] Upload via Klik Ikon Sukses (pratinjau terverifikasi).")
                    wait(5)
                    return True
                print(f"\t[-] Klik tombol '{label}' tidak memasang foto; mencoba cara lain.")
            except Exception as e:
                print(f"\t[-] Tombol foto '{labels[-1] if labels else '?'}' gagal: {e}")
                continue

        # Cara 2: inject ke semua input file, dialog dulu lalu halaman.
        print("\t[*] Mencoba inject input file...")
        for scope_name, scope in (("dialog", dialog), ("halaman", page)):
            inputs = scope.locator("input[type='file']")
            try:
                total = inputs.count()
            except Exception:
                total = 0
            for i in range(total):
                try:
                    inputs.nth(i).set_input_files(image_paths_list, timeout=5000)
                except Exception as e:
                    print(f"\t[-] Inject input {scope_name} #{i + 1} gagal: {e}")
                    continue
                if verify():
                    print("\t[+] Upload via Inject Sukses (pratinjau terverifikasi).")
                    wait(5)
                    return True
                print(f"\t[-] Inject input {scope_name} #{i + 1} tidak memasang foto.")

        print("\t[-] Gagal total upload foto. "
              f"Tombol di dialog: {', '.join([l for l in labels if l][:15])}")
        return False

    def post_to_groups(self, page, groups, image_paths_list):
        for group in groups:
            if STOP.is_set():
                print("[!] Dihentikan.")
                return
            raw_url = group.get('url') or group.get('username') or '' if isinstance(group, dict) else group
            target = parse_group_target(raw_url)
            if not target:
                print(f"[-] Link tidak valid: {raw_url}")
                continue
            target_url = target["url"]

            print(f"\n[*] Membuka: {target_url}")
            try:
                self.goto_facebook_url(page, target_url)
                wait(8)

                if page.locator("//div[@aria-label='Gabung ke grup' or @aria-label='Join group']").count() > 0:
                    print("\t⚠️ SKIP: Belum gabung grup.")
                    continue

                box_found = False
                anonymous_used = False
                try:
                    page.keyboard.press("Escape")
                    wait(1)
                except Exception:
                    pass

                # JURUS 0: Utamakan posting anonim bila grup menyediakannya.
                if PREFER_ANONYMOUS or REQUIRE_ANONYMOUS:
                    if self.open_anonymous_composer(page):
                        box_found = True
                        # Dialog dibuka dari tombol anonim, jadi mode anonim
                        # sudah aktif; jangan klik toggle lagi (bisa mati).
                        anonymous_used = True
                        print("\t[+] Kotak tulis anonim terbuka")

                # JURUS 1: Shortcut P (hanya bila dialog anonim belum terbuka;
                # menekan P saat dialog terbuka mengetik huruf p ke teks).
                if not box_found:
                    try:
                        page.locator("body").click()
                        page.keyboard.press("p")
                        wait(3)
                        if self.composer_dialog(page) is not None:
                            box_found = True
                            print("\t[+] Kotak tulis terbuka (Shortcut P)")
                    except Exception:
                        pass

                # JURUS 2: Manual Search
                if not box_found:
                    selectors = [
                        "//span[contains(text(), 'Tulis sesuatu')]",
                        "//span[contains(text(), 'Write something')]",
                        "//span[contains(text(), 'Jual Sesuatu')]",
                        "//span[contains(text(), 'Jual sesuatu')]",
                        "//span[contains(text(), 'Apa yang Anda jual')]",
                        "//span[contains(text(), 'Buat postingan')]",
                        "//span[contains(text(), 'Create post')]",
                        "//span[contains(text(), 'Diskusi')]",
                        "//div[@role='button' and contains(@aria-label, 'Buat postingan')]",
                        "//div[@role='button' and contains(@aria-label, 'Create post')]",
                        "//div[contains(@class, 'x1i10hfl') and contains(text(), 'Tulis sesuatu')]"
                    ]
                    for sel in selectors:
                        try:
                            candidate = page.locator(sel).first
                            if candidate.count() > 0 and candidate.is_visible():
                                candidate.click(timeout=5000)
                                wait(3)
                                if self.composer_dialog(page) is not None:
                                    box_found = True
                                    break
                        except Exception:
                            continue

                if not box_found:
                    print(f"\t[-] Gagal buka kotak tulis.")
                    continue

                if not self.ensure_composer_ready(page):
                    print("\t[-] Kotak tulis asli tidak muncul setelah dialog pengantar.")
                    continue

                # Composer biasa terbuka: aktifkan mode anonim di dalamnya.
                if (PREFER_ANONYMOUS or REQUIRE_ANONYMOUS) and not anonymous_used:
                    anonymous_used = self.enable_anonymous_posting(page)
                    if anonymous_used:
                        print("\t[+] Mode anonim diaktifkan")
                if REQUIRE_ANONYMOUS and not anonymous_used:
                    print("\t⚠️ SKIP: Grup tidak menyediakan posting anonim.")
                    try:
                        page.keyboard.press("Escape")
                        wait(1)
                    except Exception:
                        pass
                    continue
                if (PREFER_ANONYMOUS or REQUIRE_ANONYMOUS) and not anonymous_used:
                    print("\t[*] Opsi anonim tidak ada di grup ini; posting biasa.")

                # UPLOAD FOTO DULU, baru isi teks: composer anonim di
                # beberapa grup tidak menerima foto setelah teks terisi.
                if image_paths_list:
                    print(f"\t[*] Upload {len(image_paths_list)} foto...")
                    if not self.upload_photos(page, image_paths_list):
                        print("\t[-] Posting dibatalkan agar tidak terkirim tanpa foto.")
                        try:
                            page.keyboard.press("Escape")
                            wait(1)
                        except Exception:
                            pass
                        continue

                # ISI KONTEN
                wait(2)
                try:
                    page.locator("div[role='dialog'] div[contenteditable='true']").first.click()
                    page.keyboard.type(POST_CONTENT)
                except Exception:
                    page.keyboard.type(POST_CONTENT)

                # PERBAIKAN LOGIKA UPLOAD FOTO (V4)
                # ==================================================
                if image_paths_list:
                    print(f"\t[*] Upload {len(image_paths_list)} foto...")
                    upload_success = False

                    # CARA 1: KLIK IKON FOTO (Paling Stabil)
                    photo_icons = [
                        "//div[@aria-label='Foto/video']",
                        "//div[@aria-label='Photo/Video']",
                        "//div[@aria-label='Foto/Video']",
                        "//img[contains(@src, 'images/composer/SATP_Aa_square')]/ancestor::div[@role='button']"
                    ]

                    for icon in photo_icons:
                        try:
                            if page.locator(icon).first.is_visible():
                                with page.expect_file_chooser(timeout=5000) as fc_info:
                                    page.locator(icon).first.click()
                                file_chooser = fc_info.value
                                file_chooser.set_files(image_paths_list)
                                upload_success = True
                                print("\t[+] Upload via Klik Ikon Sukses.")
                                wait(15)
                                break
                        except Exception:
                            continue

                    # CARA 2: INJECT INPUT (Fallback)
                    if not upload_success:
                        print("\t[*] Mencoba inject input dalam dialog...")
                        try:
                            page.locator("div[role='dialog'] input[type='file']").first.set_input_files(image_paths_list)
                            upload_success = True
                            print("\t[+] Upload via Inject Sukses.")
                            wait(15)
                        except Exception:
                            print("\t[-] Gagal total upload foto.")
                    if not upload_success:
                        print("\t[-] Posting dibatalkan agar tidak terkirim tanpa foto.")
                        continue
                # ==================================================

                # KIRIM
                print("\t[*] Mengirim...")
                clicked = False
                post_buttons = [
                    "//div[@role='dialog']//div[@aria-label='Posting']",
                    "//div[@role='dialog']//div[@aria-label='Post']",
                    "//div[@role='dialog']//div[@aria-label='Kirim']",
                    "//div[@role='dialog']//span[text()='Kirim']",
                    "//div[@role='dialog']//span[text()='Post']"
                ]

                for btn in post_buttons:
                    try:
                        button = page.locator(btn).first
                        if button.is_visible() and button.get_attribute("aria-disabled") != "true":
                            button.click()
                            clicked = True
                            break
                    except Exception:
                        continue

                if clicked:
                    # Verifikasi: dialog composer harus tertutup setelah klik.
                    for _ in range(30):
                        if self.composer_dialog(page) is None:
                            break
                        wait(0.5)
                    if self.composer_dialog(page) is not None:
                        clicked = False
                        print("\t[-] Dialog masih terbuka; posting belum terkonfirmasi terkirim.")
                    else:
                        print("\t[+] Terkirim (dialog tertutup).")
                else:
                    print("\t[-] Tombol Posting tidak ditemukan; posting dibatalkan.")

                if clicked and AUTO_COMMENT_OWN_POST and COMMENT_CONTENT.strip():
                    wait(10)
                    self.comment_on_own_post(page, target_url, anonymous=anonymous_used)

                wait(5)
                # Jeda kecil antar post agar lebih natural
                per_post_delay = random.uniform(*PER_POST_DELAY_RANGE)
                print(f"\t[*] Menunggu {per_post_delay:.1f}s sebelum grup berikutnya...")
                wait(per_post_delay)

            except Exception as e:
                print(f"\t[-] Error pada grup ini: {e}")
                continue

    @staticmethod
    def _type_comment(page):
        lines = COMMENT_CONTENT.splitlines() or [COMMENT_CONTENT]
        for i, line in enumerate(lines):
            if i:
                page.keyboard.press("Shift+Enter")
            if line:
                page.keyboard.type(line)
        wait(1)
        page.keyboard.press("Enter")

    def _try_anonymous_comment(self, article):
        """Aktifkan komentar anonim bila Facebook menawarkannya di postingan ini."""
        for role in ("switch", "checkbox", "button"):
            group = article.get_by_role(role, name=ANONYMOUS_LABEL_RE)
            try:
                count = min(group.count(), 5)
            except Exception:
                continue
            for i in range(count):
                candidate = group.nth(i)
                try:
                    if candidate.is_visible() and not self._anonymous_already_on(candidate):
                        candidate.click(timeout=5000)
                        wait(1)
                        print("\t[+] Komentar anonim diaktifkan")
                        return True
                    if candidate.is_visible():
                        return True
                except Exception:
                    continue
        return False

    def comment_on_own_post(self, page, group_url, anonymous=False):
        """Cari postingan yang baru dikirim (berdasarkan baris pertama teks) lalu beri 1 komentar."""
        marker = next((l.strip() for l in POST_CONTENT.splitlines() if l.strip()), "")[:40]
        if not marker:
            return
        try:
            self.goto_facebook_url(page, group_url)
            wait(6)

            article = page.locator("div[role='article']").filter(has_text=marker).first
            if article.count() == 0:
                print("\t[-] Postingan belum muncul (mungkin menunggu persetujuan admin). Komentar dilewati.")
                return

            if anonymous:
                self._try_anonymous_comment(article)

            box_selectors = [
                "div[aria-label='Tulis komentar'][contenteditable='true']",
                "div[aria-label='Write a comment'][contenteditable='true']",
                "div[aria-label^='Komentari'][contenteditable='true']",
                "div[aria-label^='Comment as'][contenteditable='true']",
            ]
            for sel in box_selectors:
                box = article.locator(sel).first
                if box.count() > 0:
                    box.click()
                    self._type_comment(page)
                    print("\t[+] Komentar penjelasan terkirim.")
                    wait(3)
                    return

            # Jika kotak komentar belum terlihat, klik tombol Komentar dulu
            for label in ("Komentari", "Comment"):
                btn = article.locator(f"div[role='button'][aria-label='{label}']").first
                if btn.count() > 0:
                    btn.click()
                    wait(2)
                    break
            for sel in box_selectors:
                box = article.locator(sel).first
                if box.count() > 0:
                    box.click()
                    self._type_comment(page)
                    print("\t[+] Komentar penjelasan terkirim.")
                    wait(3)
                    return
            print("\t[-] Kotak komentar tidak ditemukan.")
        except Exception as e:
            print(f"\t[-] Gagal komentar: {e}")

    def _collect_group_links(self, page, path, limit=100, max_scrolls=12):
        """Buka halaman daftar/pencarian grup, scroll, kumpulkan link grup."""
        self.goto_facebook(page, path)
        wait(5)
        found, seen = [], {}
        for _ in range(max_scrolls):
            for entry in extract_group_entries(page.content()):
                key = entry["url"].lower()
                if key in seen:
                    if entry["name"] and len(entry["name"]) > len(seen[key]["name"]):
                        seen[key]["name"] = entry["name"]
                    continue
                seen[key] = entry
                found.append(entry)
                if len(found) >= limit:
                    return found
            try:
                page.mouse.wheel(0, 4000)
            except Exception:
                page.keyboard.press("End")
            wait(2)
        return found

    def collect_joined_groups(self, page, limit=200):
        """Daftar grup yang sudah diikuti akun ini."""
        print("	[*] Mengumpulkan grup yang diikuti akun...")
        return self._collect_group_links(
            page, "/groups/joins/", limit=limit)

    def search_groups(self, page, keyword, limit=30):
        """Cari grup dari kata kunci. Hasilnya kandidat; belum tentu diikuti."""
        from urllib.parse import quote_plus
        keyword = str(keyword or "").strip()
        if not keyword:
            raise ValueError("Kata kunci pencarian grup kosong.")
        print(f"	[*] Mencari grup: {keyword}")
        return self._collect_group_links(
            page,
            f"/search/groups/?q={quote_plus(keyword)}",
            limit=limit)

    def add_groups_from_account(self, page, groups_list):
        """Tambahkan grup yang diikuti akun ke groups_list; kembalikan jumlah baru."""
        found = self.collect_joined_groups(page)
        existing = {
            target["username"]
            for g in groups_list
            if isinstance(g, dict)
            for target in [parse_group_target(g.get('url') or g.get('username') or '')]
            if target
        }
        added = 0
        for entry in found:
            target = parse_group_target(entry["url"])
            if target and target["username"] not in existing:
                groups_list.append({"name": entry.get("name", ""),
                                    "url": target["url"],
                                    "username": target["username"]})
                existing.add(target["username"])
                added += 1
        return added


def _open_account_page(account_file):
    """Buka browser+halaman dengan sesi akun; kembalikan (bot, context, page)."""
    account_file = safe_session_filename(account_file)
    if not os.path.exists(account_file):
        raise ValueError(f"File sesi {account_file} belum ada.")
    bot = FacebookGroupSpam()
    try:
        context = bot.browser.new_context(no_viewport=True)
        with open(account_file, encoding="utf-8") as f:
            context.add_cookies(json.load(f))
        page = context.new_page()
        bot.goto_facebook(page, "/")
        wait(5)
        if page.locator("input[name='email']").count() > 0:
            raise ValueError(f"Sesi {account_file} mati; buat sesi login ulang.")
        return bot, context, page
    except Exception:
        bot.close()
        raise


def discover_groups(account_file, mode="joined", keyword="", limit=100):
    """Temukan grup memakai sesi satu akun; kembalikan [{name, url}].

    mode="joined": grup yang sudah diikuti akun (siap diposting).
    mode="search": kandidat grup dari kata kunci (perlu gabung manual dulu;
    fungsi ini tidak pernah mengklik Gabung dan tidak posting apa pun).
    """
    bot, context, page = _open_account_page(account_file)
    try:
        if mode == "search":
            return bot.search_groups(page, keyword, limit=limit)
        return bot.collect_joined_groups(page, limit=limit)
    finally:
        context.close()
        bot.close()


def clean_group_name(title):
    """Bersihkan judul halaman grup menjadi nama grup."""
    name = " ".join(str(title or "").split())
    for suffix in (" | Facebook", " - Facebook"):
        if name.endswith(suffix):
            name = name[: -len(suffix)].strip()
    if name.lower() in ("facebook", "grup", "groups", ""):
        return ""
    return name


def resolve_group_names(account_file, urls):
    """Kunjungi tiap link grup dan ambil nama grupnya; kembalikan [{name,url}]."""
    bot, context, page = _open_account_page(account_file)
    results = []
    try:
        for url in urls:
            target = parse_group_target(url)
            if not target:
                continue
            name = ""
            try:
                page.goto(target["url"], timeout=60000,
                          wait_until="domcontentloaded")
                wait(4)
                try:
                    heading = page.locator("h1").first.inner_text(timeout=3000)
                    name = clean_group_name(heading)
                except Exception:
                    pass
                if not name:
                    name = clean_group_name(page.title())
                # Link share berubah menjadi link grup biasa setelah redirect.
                final = parse_group_target(page.url)
                if final:
                    target = final
            except Exception as e:
                print(f"[-] Gagal mengambil nama grup {url}: {e}")
            print(f"[*] {name or '(nama tidak ditemukan)'} | {target['url']}")
            results.append({"name": name, "url": target["url"]})
            wait(2)
        return results
    finally:
        context.close()
        bot.close()


if __name__ == "__main__":
    FacebookGroupSpam().run()