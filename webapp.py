"""Dashboard web + API autopost untuk VPS.

Jalankan hanya di belakang HTTPS (lihat DEPLOY_VPS.md). Konfigurasi lewat
environment:
  AUTOPOST_PASSWORD   password dashboard (wajib)
  AUTOPOST_API_KEY    kunci API untuk Muse/otomasi (wajib untuk /api/*)
  AUTOPOST_SECRET     secret cookie login dashboard
  AUTOPOST_DATA_DIR   folder data (cookie sesi, groups.json, upload)
"""
import builtins
import hmac
import json
import os
import secrets
import threading
import time
from collections import deque

from flask import Flask, jsonify, redirect, request, session, url_for
from werkzeug.utils import secure_filename

import main as bot

DATA_DIR = os.environ.get("AUTOPOST_DATA_DIR", os.path.join(os.path.expanduser("~"), "AutoPostFB"))
os.makedirs(DATA_DIR, exist_ok=True)
os.chdir(DATA_DIR)
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)
SETTINGS_FILE = os.path.join(DATA_DIR, "web_settings.json")

app = Flask(__name__)
app.secret_key = os.environ.get("AUTOPOST_SECRET") or secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

PASSWORD = os.environ.get("AUTOPOST_PASSWORD", "")
API_KEY = os.environ.get("AUTOPOST_API_KEY", "")

_state_lock = threading.Lock()
_state = {"running": False, "started_at": None, "finished_at": None, "log": deque(maxlen=800)}
_original_print = builtins.print


def _log_print(*args, **kwargs):
    text = " ".join(str(a) for a in args)
    with _state_lock:
        for line in text.splitlines() or [""]:
            _state["log"].append(line)
    _original_print(*args, **kwargs)


def _status():
    with _state_lock:
        return {
            "running": _state["running"],
            "started_at": _state["started_at"],
            "finished_at": _state["finished_at"],
            "log": list(_state["log"]),
            "sessions": sorted(
                f for f in os.listdir(DATA_DIR)
                if f.endswith(".json") and f not in ("groups.json", "settings.json", "web_settings.json")
            ),
        }


def validate_job(data):
    """Validasi payload posting; kembalikan dict siap jalan atau raise ValueError."""
    post = str(data.get("post") or "").strip()
    if not post:
        raise ValueError("Teks postingan belum diisi.")
    accounts = bot.parse_session_filenames(data.get("accounts") or "")
    groups_by_account = bot.parse_groups_by_account(data.get("groups") or "", accounts)
    missing = [a for a in accounts if not os.path.exists(os.path.join(DATA_DIR, a))]
    if missing:
        raise ValueError("File sesi belum ada di server: " + ", ".join(missing))
    try:
        dmin = float(data.get("delay_min", 30))
        dmax = float(data.get("delay_max", 60))
        batch = float(data.get("batch_delay", 900))
    except (TypeError, ValueError):
        raise ValueError("Jeda harus berupa angka detik.")
    error = bot.validate_delays(dmin, dmax, batch)
    if error:
        raise ValueError(error)
    images = []
    for name in data.get("images") or []:
        path = os.path.join(UPLOAD_DIR, secure_filename(str(name)))
        if not os.path.exists(path):
            raise ValueError(f"Foto tidak ditemukan di server: {name}")
        images.append(path)
    return {
        "post": post,
        "comment": str(data.get("comment") or "").strip(),
        "accounts": accounts,
        "groups_by_account": groups_by_account,
        "delay_min": dmin,
        "delay_max": dmax,
        "batch_delay": batch,
        "loop": bool(data.get("loop")),
        "prefer_anonymous": data.get("prefer_anonymous") is not False,
        "require_anonymous": bool(data.get("require_anonymous")),
        "images": images,
    }


def _run_job(job):
    with _state_lock:
        _state["running"] = True
        _state["started_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        _state["finished_at"] = None
        _state["log"].clear()
    builtins.print = _log_print
    try:
        with open(os.path.join(DATA_DIR, "groups.json"), "w", encoding="utf-8") as f:
            json.dump(
                {name: [{"url": g} for g in links]
                 for name, links in job["groups_by_account"].items()},
                f, indent=2)
        bot.STOP.clear()
        bot.CREATE_SESSION = False
        bot.POST_CONTENT = job["post"]
        bot.COMMENT_CONTENT = job["comment"]
        bot.AUTO_COMMENT_OWN_POST = bool(job["comment"])
        bot.ACCOUNTS_LIST = job["accounts"]
        bot.IMAGE_FILENAMES = job["images"]
        bot.PER_POST_DELAY_RANGE = (job["delay_min"], job["delay_max"])
        bot.LOOP_POSTING = job["loop"]
        bot.PREFER_ANONYMOUS = job["prefer_anonymous"]
        bot.REQUIRE_ANONYMOUS = job["require_anonymous"]
        bot.BATCH_DELAY_SECONDS = job["batch_delay"]
        bot.AUTO_ADD_GROUPS = False
        bot.FacebookGroupSpam().run()
    except Exception as e:  # noqa: BLE001 - laporkan ke log dashboard
        print(f"[-] Error: {e}")
    finally:
        print("[*] Selesai / berhenti.")
        builtins.print = _original_print
        with _state_lock:
            _state["running"] = False
            _state["finished_at"] = time.strftime("%Y-%m-%d %H:%M:%S")


def start_job(data):
    job = validate_job(data)
    with _state_lock:
        if _state["running"]:
            raise RuntimeError("Autopost sedang berjalan. Tunggu selesai atau klik Berhenti.")
    threading.Thread(target=_run_job, args=(job,), daemon=True).start()
    return job


def _logged_in():
    return bool(session.get("logged_in"))


def _csrf_ok():
    token = session.get("csrf", "")
    return bool(token) and hmac.compare_digest(token, request.form.get("csrf", ""))


def _api_authorized():
    if not API_KEY:
        return False
    header = request.headers.get("Authorization", "")
    return hmac.compare_digest(header, f"Bearer {API_KEY}")


def _load_settings():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_settings(data):
    keep = {k: data.get(k, "") for k in
            ("post", "comment", "accounts", "groups", "delay_min", "delay_max", "batch_delay")}
    keep["loop"] = bool(data.get("loop"))
    keep["prefer_anonymous"] = data.get("prefer_anonymous") is not False
    keep["require_anonymous"] = bool(data.get("require_anonymous"))
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(keep, f, indent=2)


PAGE = """<!doctype html><html lang="id"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Auto Post Facebook Group</title>
<style>
body{font-family:system-ui,sans-serif;margin:0;background:#f4f4f5;color:#18181b}
main{max-width:760px;margin:0 auto;padding:16px}
.card{background:#fff;border:1px solid #e4e4e7;border-radius:12px;padding:16px;margin-bottom:16px}
label{display:block;font-weight:600;margin:12px 0 4px}
textarea,input{width:100%;box-sizing:border-box;padding:10px;border:1px solid #d4d4d8;border-radius:8px;font:inherit}
.row{display:flex;gap:12px}.row>div{flex:1}
button{background:#2563eb;color:#fff;border:0;border-radius:8px;padding:12px 18px;font:inherit;font-weight:600}
button.stop{background:#dc2626}button.plain{background:#52525b}
pre{background:#18181b;color:#fafafa;border-radius:8px;padding:12px;white-space:pre-wrap;word-break:break-word;max-height:420px;overflow:auto}
.msg{background:#fef3c7;border:1px solid #f59e0b;border-radius:8px;padding:10px;margin-bottom:12px}
small{color:#52525b}
</style></head><body><main>
<h1>Auto Post Facebook Group</h1>
{% if message %}<div class="msg">{{ message }}</div>{% endif %}
<div class="card"><h2>Sesi login di server</h2>
<p>{{ sessions|join(", ") if sessions else "Belum ada file sesi." }}</p>
<form method="post" action="/upload-session" enctype="multipart/form-data">
<input type="hidden" name="csrf" value="{{ csrf }}">
<label>Upload file sesi (akun1.json, akun2.json, akun3.json)</label>
<input type="file" name="session_file" accept=".json" required>
<p><button class="plain" type="submit">Upload sesi</button></p></form>
<small>File sesi berisi cookie login. Jangan bagikan ke siapa pun.</small></div>

<div class="card"><h2>Posting</h2>
<form method="post" action="/run" enctype="multipart/form-data">
<input type="hidden" name="csrf" value="{{ csrf }}">
<label>Teks postingan</label>
<textarea name="post" rows="5" required>{{ s.get("post","") }}</textarea>
<label>Komentar penjelasan (opsional)</label>
<textarea name="comment" rows="3">{{ s.get("comment","") }}</textarea>
<label>Nama file sesi (pisahkan dengan koma)</label>
<input name="accounts" value="{{ s.get("accounts","akun1.json, akun2.json, akun3.json") }}">
<label>Daftar grup per akun</label>
<textarea name="groups" rows="10" required>{{ s.get("groups","[akun1.json]\\n\\n[akun2.json]\\n\\n[akun3.json]\\n") }}</textarea>
<small>Satu link grup per baris di bawah judul akunnya. Link share facebook.com/share/g/... boleh.</small>
<label>Foto (opsional)</label>
<input type="file" name="photo" accept="image/*">
<div class="row">
<div><label>Jeda antar grup min (detik)</label><input name="delay_min" type="number" min="0" step="any" value="{{ s.get("delay_min",30) }}"></div>
<div><label>Jeda antar grup maks (detik)</label><input name="delay_max" type="number" min="0" step="any" value="{{ s.get("delay_max",60) }}"></div>
<div><label>Jeda putaran (detik)</label><input name="batch_delay" type="number" min="5" step="any" value="{{ s.get("batch_delay",900) }}"></div>
</div>
<label><input type="checkbox" name="loop" style="width:auto" {% if s.get("loop") %}checked{% endif %}> Ulangi terus</label>
<label><input type="checkbox" name="prefer_anonymous" style="width:auto" {% if s.get("prefer_anonymous") is not false %}checked{% endif %}> Utamakan posting anonim bila grup menyediakannya</label>
<label><input type="checkbox" name="require_anonymous" style="width:auto" {% if s.get("require_anonymous") %}checked{% endif %}> Wajib anonim (lewati grup tanpa opsi anonim)</label>
<p><button type="submit">▶ Mulai</button></p>
</form>
<form method="post" action="/stop">
<input type="hidden" name="csrf" value="{{ csrf }}">
<button class="stop" type="submit">■ Berhenti</button>
</form></div>

<div class="card"><h2>Status &amp; Log</h2>
<p id="status">Memuat…</p><pre id="log"></pre></div>
<form method="post" action="/logout">
<input type="hidden" name="csrf" value="{{ csrf }}">
<button class="plain" type="submit">Keluar</button></form>
</main>
<script>
async function refresh(){
  const r = await fetch("/status"); if(!r.ok) return;
  const d = await r.json();
  document.getElementById("status").textContent =
    d.running ? "Sedang berjalan sejak " + d.started_at :
    (d.finished_at ? "Terakhir selesai " + d.finished_at : "Belum pernah dijalankan.");
  const log = document.getElementById("log");
  log.textContent = d.log.join("\\n"); log.scrollTop = log.scrollHeight;
}
refresh(); setInterval(refresh, 3000);
</script></body></html>"""

LOGIN_PAGE = """<!doctype html><html lang="id"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Masuk — Auto Post</title>
<style>body{font-family:system-ui,sans-serif;background:#f4f4f5}
main{max-width:360px;margin:10vh auto;background:#fff;border:1px solid #e4e4e7;border-radius:12px;padding:20px}
input{width:100%;box-sizing:border-box;padding:10px;border:1px solid #d4d4d8;border-radius:8px;font:inherit}
button{width:100%;background:#2563eb;color:#fff;border:0;border-radius:8px;padding:12px;font:inherit;font-weight:600;margin-top:12px}
.msg{background:#fee2e2;border:1px solid #ef4444;border-radius:8px;padding:10px}</style>
</head><body><main><h1>Auto Post</h1>
{% if message %}<div class="msg">{{ message }}</div>{% endif %}
<form method="post"><label>Password dashboard</label>
<input type="password" name="password" autofocus required>
<button type="submit">Masuk</button></form></main></body></html>"""


@app.get("/healthz")
def healthz():
    return jsonify(ok=True)


@app.route("/login", methods=["GET", "POST"])
def login():
    if not PASSWORD:
        return "AUTOPOST_PASSWORD belum diatur di server.", 500
    message = ""
    if request.method == "POST":
        if hmac.compare_digest(request.form.get("password", ""), PASSWORD):
            session["logged_in"] = True
            session["csrf"] = secrets.token_hex(16)
            return redirect(url_for("index"))
        message = "Password salah."
        time.sleep(1)
    from flask import render_template_string
    return render_template_string(LOGIN_PAGE, message=message)


@app.post("/logout")
def logout():
    if _logged_in() and _csrf_ok():
        session.clear()
    return redirect(url_for("login"))


@app.get("/")
def index():
    if not _logged_in():
        return redirect(url_for("login"))
    from flask import render_template_string
    return render_template_string(
        PAGE, message=request.args.get("message", ""), csrf=session.get("csrf", ""),
        sessions=_status()["sessions"], s=_load_settings())


@app.get("/status")
def status():
    if not _logged_in():
        return jsonify(error="Belum login."), 401
    return jsonify(_status())


@app.post("/upload-session")
def upload_session():
    if not _logged_in():
        return redirect(url_for("login"))
    if not _csrf_ok():
        return "Token tidak valid.", 400
    file = request.files.get("session_file")
    if not file or not file.filename:
        return redirect(url_for("index", message="Pilih file sesi dulu."))
    try:
        name = bot.safe_session_filename(file.filename)
        cookies = json.loads(file.read().decode("utf-8"))
        if not isinstance(cookies, list) or not cookies or not all(
                isinstance(c, dict) and c.get("name") and c.get("value") for c in cookies):
            raise ValueError("Isi file bukan daftar cookie yang valid.")
    except Exception as e:
        return redirect(url_for("index", message=f"File sesi ditolak: {e}"))
    path = os.path.join(DATA_DIR, name)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cookies, f)
    os.chmod(path, 0o600)
    return redirect(url_for("index", message=f"Sesi {name} tersimpan di server."))


@app.post("/run")
def run():
    if not _logged_in():
        return redirect(url_for("login"))
    if not _csrf_ok():
        return "Token tidak valid.", 400
    data = {k: request.form.get(k, "") for k in
            ("post", "comment", "accounts", "groups", "delay_min", "delay_max", "batch_delay")}
    data["loop"] = bool(request.form.get("loop"))
    data["prefer_anonymous"] = bool(request.form.get("prefer_anonymous"))
    data["require_anonymous"] = bool(request.form.get("require_anonymous"))
    data["images"] = []
    photo = request.files.get("photo")
    if photo and photo.filename:
        name = secure_filename(photo.filename)
        photo.save(os.path.join(UPLOAD_DIR, name))
        data["images"] = [name]
    _save_settings(data)
    try:
        start_job(data)
    except (ValueError, RuntimeError) as e:
        return redirect(url_for("index", message=str(e)))
    return redirect(url_for("index", message="Autopost dimulai. Lihat Log di bawah."))


@app.post("/stop")
def stop():
    if not _logged_in():
        return redirect(url_for("login"))
    if not _csrf_ok():
        return "Token tidak valid.", 400
    bot.STOP.set()
    return redirect(url_for("index", message="Berhenti diminta; menunggu langkah saat ini selesai."))


@app.get("/api/status")
def api_status():
    if not _api_authorized():
        return jsonify(error="API key tidak valid."), 401
    return jsonify(_status())


@app.post("/api/run")
def api_run():
    if not _api_authorized():
        return jsonify(error="API key tidak valid."), 401
    data = request.get_json(silent=True) or {}
    # Izinkan accounts sebagai list dan groups sebagai dict per akun.
    if isinstance(data.get("accounts"), list):
        data["accounts"] = ", ".join(str(a) for a in data["accounts"])
    if isinstance(data.get("groups"), dict):
        data["groups"] = "\n".join(
            f"[{name}]\n" + "\n".join(str(g) for g in links)
            for name, links in data["groups"].items())
    try:
        job = start_job(data)
    except ValueError as e:
        return jsonify(error=str(e)), 400
    except RuntimeError as e:
        return jsonify(error=str(e)), 409
    return jsonify(ok=True, accounts=job["accounts"],
                   groups={k: len(v) for k, v in job["groups_by_account"].items()}), 202


@app.post("/api/discover")
def api_discover():
    if not _api_authorized():
        return jsonify(error="API key tidak valid."), 401
    data = request.get_json(silent=True) or {}
    try:
        account = bot.safe_session_filename(data.get("account") or "")
        mode = data.get("mode") or "joined"
        if mode not in ("joined", "search"):
            raise ValueError("mode harus 'joined' atau 'search'.")
        limit = max(1, min(int(data.get("limit", 100)), 200))
        entries = bot.discover_groups(account, mode=mode,
                                   keyword=data.get("keyword", ""), limit=limit)
    except (ValueError, TypeError) as e:
        return jsonify(error=str(e)), 400
    return jsonify(ok=True, account=account, mode=mode, groups=entries)


@app.post("/api/stop")
def api_stop():
    if not _api_authorized():
        return jsonify(error="API key tidak valid."), 401
    bot.STOP.set()
    return jsonify(ok=True)


if __name__ == "__main__":
    if not PASSWORD:
        raise SystemExit("Atur AUTOPOST_PASSWORD dulu (lihat DEPLOY_VPS.md).")
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "8000")))
