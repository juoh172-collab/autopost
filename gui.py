import json
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

# Semua data (cookie, daftar grup, pengaturan) disimpan di folder ini
DATA_DIR = os.path.join(os.path.expanduser("~"), "AutoPostFB")
os.makedirs(DATA_DIR, exist_ok=True)
os.chdir(DATA_DIR)

import main as bot  # noqa: E402

SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")


class QueueWriter:
    def __init__(self, q):
        self.q = q

    def write(self, text):
        if text:
            self.q.put(text)

    def flush(self):
        pass


class App:
    def __init__(self, root):
        self.root = root
        root.title("Auto Post Facebook Group")
        root.geometry("760x860")
        self.log_q = queue.Queue()
        self.thread = None
        self.images = []
        self.pending_ids = []

        sys.stdout = QueueWriter(self.log_q)
        sys.stderr = QueueWriter(self.log_q)

        pad = {"padx": 8, "pady": 4}
        # Seluruh isi jendela bisa di-scroll: bagian Komentar pending
        # membuat tampilan lebih tinggi dari layar, dan Log di paling
        # bawah harus tetap bisa dicapai (terbukti 2026-12-20).
        canvas = tk.Canvas(root, highlightthickness=0)
        scrollbar = ttk.Scrollbar(root, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        frm = ttk.Frame(canvas)
        window_id = canvas.create_window((0, 0), window=frm, anchor="nw")
        frm.bind("<Configure>", lambda e: canvas.configure(
            scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(
            window_id, width=e.width))

        def on_mousewheel(event):
            # macOS: delta kecil; Windows/Linux: kelipatan 120.
            step = -1 if event.delta > 0 else 1
            canvas.yview_scroll(step * max(1, abs(event.delta) // 120), "units")
        canvas.bind_all("<MouseWheel>", on_mousewheel)

        # Akun
        r = ttk.LabelFrame(frm, text="Akun")
        r.pack(fill="x", **pad)
        ttk.Label(r, text="Nama file sesi (pisahkan dengan koma untuk banyak akun):").pack(side="left", **pad)
        self.account = tk.StringVar(value="akun1.json")
        ttk.Entry(r, textvariable=self.account, width=38).pack(side="left", **pad)
        ttk.Button(r, text="Buat Sesi Login", command=self.create_session).pack(side="left", **pad)

        # Teks postingan
        r = ttk.LabelFrame(frm, text="Teks postingan")
        r.pack(fill="both", **pad)
        self.post_text = scrolledtext.ScrolledText(r, height=5, wrap="word")
        self.post_text.pack(fill="both", padx=6, pady=6)

        # Komentar
        r = ttk.LabelFrame(frm, text="Komentar penjelasan di postingan sendiri (kosongkan jika tidak dipakai)")
        r.pack(fill="both", **pad)
        self.comment_text = scrolledtext.ScrolledText(r, height=3, wrap="word")
        self.comment_text.pack(fill="both", padx=6, pady=6)

        # Foto
        r = ttk.LabelFrame(frm, text="Foto (opsional)")
        r.pack(fill="x", **pad)
        self.img_list = tk.Listbox(r, height=3)
        self.img_list.pack(side="left", fill="x", expand=True, padx=6, pady=6)
        b = ttk.Frame(r)
        b.pack(side="right", padx=6)
        ttk.Button(b, text="Tambah", command=self.add_images).pack(fill="x")
        ttk.Button(b, text="Hapus", command=self.remove_image).pack(fill="x")

        # Grup
        r = ttk.LabelFrame(frm, text="Daftar grup (satu link per baris; untuk grup berbeda per akun, beri judul [akun1.json], [akun2.json], dst.)")
        r.pack(fill="both", **pad)
        self.groups_text = scrolledtext.ScrolledText(r, height=4, wrap="none")
        self.groups_text.pack(fill="both", padx=6, pady=6)

        # Temukan grup
        r = ttk.LabelFrame(frm, text="Temukan grup otomatis")
        r.pack(fill="x", **pad)
        ttk.Button(r, text="Ambil grup yang diikuti tiap akun",
                   command=lambda: self.discover("joined")).pack(side="left", **pad)
        ttk.Label(r, text="Kata kunci:").pack(side="left", **pad)
        self.group_keyword = tk.StringVar()
        ttk.Entry(r, textvariable=self.group_keyword, width=22).pack(side="left")
        ttk.Button(r, text="Cari grup",
                   command=lambda: self.discover("search")).pack(side="left", **pad)
        ttk.Button(r, text="Ubah link jadi nama grup",
                   command=self.resolve_names).pack(side="left", **pad)

        # Jeda
        r = ttk.LabelFrame(frm, text="Jeda")
        r.pack(fill="x", **pad)
        self.dmin = tk.StringVar(value="10")
        self.dmax = tk.StringVar(value="25")
        self.batch = tk.StringVar(value="120")
        self.loop = tk.BooleanVar(value=False)
        ttk.Label(r, text="Antar grup (detik):").pack(side="left", **pad)
        ttk.Entry(r, textvariable=self.dmin, width=5).pack(side="left")
        ttk.Label(r, text="s/d").pack(side="left", **pad)
        ttk.Entry(r, textvariable=self.dmax, width=5).pack(side="left")
        ttk.Checkbutton(r, text="Ulangi terus", variable=self.loop).pack(side="left", padx=16)
        self.prefer_anonymous = tk.BooleanVar(value=True)
        self.require_anonymous = tk.BooleanVar(value=False)
        ttk.Checkbutton(r, text="Utamakan anonim", variable=self.prefer_anonymous).pack(side="left", padx=4)
        ttk.Checkbutton(r, text="Wajib anonim", variable=self.require_anonymous).pack(side="left", padx=4)
        ttk.Label(r, text="Jeda putaran (detik):").pack(side="left")
        ttk.Entry(r, textvariable=self.batch, width=6).pack(side="left", **pad)

        # Tombol
        r = ttk.Frame(frm)
        r.pack(fill="x", **pad)
        self.start_btn = ttk.Button(r, text="▶ Mulai", command=self.start)
        self.start_btn.pack(side="left", **pad)
        self.stop_btn = ttk.Button(r, text="■ Berhenti", command=self.stop, state="disabled")
        self.stop_btn.pack(side="left", **pad)

        # Komentar pending (menunggu persetujuan admin grup)
        r = ttk.LabelFrame(frm, text="Komentar pending (menunggu persetujuan admin)")
        r.pack(fill="x", **pad)
        self.pending_list = tk.Listbox(r, height=3)
        self.pending_list.pack(side="left", fill="x", expand=True, padx=6, pady=6)
        b = ttk.Frame(r)
        b.pack(side="right", padx=6)
        ttk.Button(b, text="Cek komentar pending",
                   command=self.check_pending).pack(fill="x")
        ttk.Button(b, text="Hapus item terpilih",
                   command=self.remove_pending).pack(fill="x")
        ttk.Button(b, text="Hapus semua",
                   command=self.clear_pending).pack(fill="x")

        # Log
        r = ttk.LabelFrame(frm, text="Log")
        r.pack(fill="both", expand=True, **pad)
        self.log = scrolledtext.ScrolledText(r, height=8, state="disabled")
        self.log.pack(fill="both", expand=True, padx=6, pady=6)

        self.load_settings()
        self.refresh_pending()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.poll_log()

    # ---------- util ----------
    def poll_log(self):
        try:
            while True:
                text = self.log_q.get_nowait()
                self.log.configure(state="normal")
                self.log.insert("end", text)
                self.log.see("end")
                self.log.configure(state="disabled")
        except queue.Empty:
            pass
        self.root.after(200, self.poll_log)

    def add_images(self):
        files = filedialog.askopenfilenames(
            filetypes=[("Gambar", "*.jpg *.jpeg *.png *.webp")])
        for f in files:
            if f not in self.images:
                self.images.append(f)
                self.img_list.insert("end", f)

    def remove_image(self):
        for i in reversed(self.img_list.curselection()):
            self.img_list.delete(i)
            del self.images[i]

    def save_settings(self):
        data = {
            "account": self.account.get(),
            "post": self.post_text.get("1.0", "end").strip(),
            "comment": self.comment_text.get("1.0", "end").strip(),
            "images": self.images,
            "groups": self.groups_text.get("1.0", "end").strip(),
            "dmin": self.dmin.get(), "dmax": self.dmax.get(),
            "batch": self.batch.get(), "loop": self.loop.get(),
            "prefer_anonymous": self.prefer_anonymous.get(),
            "require_anonymous": self.require_anonymous.get(),
        }
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def load_settings(self):
        if not os.path.exists(SETTINGS_FILE):
            return
        try:
            with open(SETTINGS_FILE, encoding="utf-8") as f:
                d = json.load(f)
            if not isinstance(d, dict):
                return
        except Exception:
            return
        self.account.set(d.get("account", "akun1.json"))
        self.post_text.insert("1.0", d.get("post", ""))
        self.comment_text.insert("1.0", d.get("comment", ""))
        self.groups_text.insert("1.0", d.get("groups", ""))
        images = d.get("images", [])
        for p in images if isinstance(images, list) else []:
            if isinstance(p, str) and os.path.exists(p):
                self.images.append(p)
                self.img_list.insert("end", p)
        self.dmin.set(str(d.get("dmin", "10")))
        self.dmax.set(str(d.get("dmax", "25")))
        self.batch.set(str(d.get("batch", "120")))
        self.loop.set(d.get("loop") is True)
        self.prefer_anonymous.set(d.get("prefer_anonymous") is not False)
        self.require_anonymous.set(d.get("require_anonymous") is True)

    def set_running(self, running):
        self.start_btn.configure(state="disabled" if running else "normal")
        self.stop_btn.configure(state="normal" if running else "disabled")
        if not running:
            self.refresh_pending()

    # ---------- komentar pending ----------
    def refresh_pending(self):
        entries, dropped = bot.prune_pending_comments(bot.load_pending_comments())
        if dropped:
            bot.save_pending_comments(entries)
        self.pending_ids = [e.get("id") for e in entries]
        self.pending_list.delete(0, "end")
        if not entries:
            self.pending_list.insert("end", "(tidak ada komentar pending)")
        for entry in entries:
            self.pending_list.insert("end", bot.format_pending_line(entry))

    def remove_pending(self):
        selection = self.pending_list.curselection()
        if not selection or selection[0] >= len(self.pending_ids):
            messagebox.showwarning("Komentar pending", "Pilih item pending dulu.")
            return
        bot.remove_pending_comment(self.pending_ids[selection[0]])
        self.refresh_pending()
        print("[*] Satu item komentar pending dihapus manual.")

    def clear_pending(self):
        if not self.pending_ids:
            return
        if not messagebox.askyesno(
                "Komentar pending",
                f"Hapus semua {len(self.pending_ids)} komentar pending? "
                "Komentar itu tidak akan dikirim lagi."):
            return
        bot.clear_pending_comments()
        self.refresh_pending()
        print("[*] Semua komentar pending dihapus manual.")

    def check_pending(self):
        if self.thread and self.thread.is_alive():
            messagebox.showwarning("Sedang berjalan", "Tunggu proses saat ini selesai.")
            return
        entries = bot.load_pending_comments()
        if not entries:
            messagebox.showinfo("Komentar pending", "Tidak ada komentar pending.")
            self.refresh_pending()
            return
        accounts = []
        for entry in entries:
            if entry.get("account") not in accounts:
                accounts.append(entry["account"])
        missing = [a for a in accounts
                   if not os.path.exists(os.path.join(DATA_DIR, a))]
        if missing:
            messagebox.showwarning("Belum login", "File sesi belum ada: " + ", ".join(missing))
            return
        bot.STOP.clear()

        def work():
            try:
                bot.check_pending_comments(accounts)
            except Exception as e:
                print(f"[-] Gagal cek komentar pending: {e}")
            finally:
                self.root.after(0, lambda: self.set_running(False))

        self.set_running(True)
        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()

    # ---------- aksi ----------
    def create_session(self):
        if self.thread and self.thread.is_alive():
            return
        try:
            names = bot.parse_session_filenames(self.account.get().strip() or "akun1.json")
        except ValueError as e:
            messagebox.showwarning("Nama file sesi", str(e))
            return
        if len(names) > 1:
            messagebox.showwarning(
                "Nama file sesi",
                "Buat sesi login satu per satu: isi satu nama file saja "
                "(mis. akun2.json), klik 'Buat Sesi Login', lalu ulangi "
                "untuk akun berikutnya.")
            return
        name = names[0]
        self.account.set(name)
        bot.STOP.clear()
        done = threading.Event()

        def ask():
            messagebox.showinfo(
                "Login",
                "Login ke Facebook di jendela browser yang terbuka.\n"
                "Setelah masuk ke Beranda, klik OK di sini.")
            done.set()

        def wait_fn():
            self.root.after(0, ask)
            done.wait()

        def work():
            app = None
            try:
                app = bot.FacebookGroupSpam()
                app.create_new_session(filename=name, wait_fn=wait_fn)
            except Exception as e:
                print(f"[-] Gagal membuat sesi: {e}")
            finally:
                if app:
                    try:
                        app.close()
                    except Exception:
                        pass
                self.root.after(0, lambda: self.set_running(False))

        self.set_running(True)
        self.stop_btn.configure(state="disabled")
        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()

    def discover(self, mode):
        if self.thread and self.thread.is_alive():
            messagebox.showwarning("Sedang berjalan", "Tunggu proses saat ini selesai.")
            return
        try:
            accounts = bot.parse_session_filenames(self.account.get().strip())
        except ValueError as e:
            messagebox.showwarning("Nama file sesi", str(e))
            return
        missing = [a for a in accounts if not os.path.exists(os.path.join(DATA_DIR, a))]
        if missing:
            messagebox.showwarning("Belum login", "File sesi belum ada: " + ", ".join(missing))
            return
        keyword = self.group_keyword.get().strip()
        if mode == "search" and not keyword:
            messagebox.showwarning("Kata kunci", "Isi kata kunci pencarian grup dulu.")
            return
        existing = self.groups_text.get("1.0", "end")

        def work():
            text = existing
            try:
                targets = accounts if mode == "joined" else accounts[:1]
                for account in targets:
                    entries = bot.discover_groups(account, mode=mode, keyword=keyword)
                    text, added = bot.merge_groups_text(text, account, entries, accounts)
                    print(f"[+] {account}: ditemukan {len(entries)} grup, {added} baru ditambahkan ke daftar.")
                    if not entries:
                        print(f"[!] {account}: tidak ada grup yang ditemukan. Akun ini mungkin "
                              "belum mengikuti grup, atau sesinya perlu dibuat ulang.")
                    for entry in entries:
                        print(f"    {bot.format_group_line(entry)}")
                if mode == "search":
                    print("[!] Hasil pencarian adalah kandidat. Gabung grupnya manual dulu; "
                          "aplikasi tidak mengklik Gabung dan grup yang belum diikuti akan dilewati saat posting.")
                def apply_text():
                    self.groups_text.delete("1.0", "end")
                    self.groups_text.insert("1.0", text)
                    self.save_settings()
                self.root.after(0, apply_text)
            except Exception as e:
                print(f"[-] Gagal menemukan grup: {e}")
            finally:
                self.root.after(0, lambda: self.set_running(False))

        self.set_running(True)
        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()

    def resolve_names(self):
        """Kunjungi link grup di daftar dan ganti tampilannya jadi nama grup."""
        if self.thread and self.thread.is_alive():
            messagebox.showwarning("Sedang berjalan", "Tunggu proses saat ini selesai.")
            return
        try:
            accounts = bot.parse_session_filenames(self.account.get().strip())
            sections = bot.parse_named_groups_by_account(
                self.groups_text.get("1.0", "end"), accounts)
        except ValueError as e:
            messagebox.showwarning("Daftar grup", str(e))
            return
        missing = [a for a in accounts if not os.path.exists(os.path.join(DATA_DIR, a))]
        if missing:
            messagebox.showwarning("Belum login", "File sesi belum ada: " + ", ".join(missing))
            return

        def work():
            try:
                for account in accounts:
                    unnamed = [e["url"] for e in sections[account] if not e["name"]]
                    if not unnamed:
                        continue
                    print(f"[*] {account}: mengambil nama {len(unnamed)} grup...")
                    resolved = bot.resolve_group_names(account, unnamed)
                    by_url = {e["url"]: e for e in resolved}
                    sections[account] = [
                        by_url.get(e["url"], e) if not e["name"] else e
                        for e in sections[account]]
                text = bot.format_groups_text(sections, accounts)
                def apply_text():
                    self.groups_text.delete("1.0", "end")
                    self.groups_text.insert("1.0", text)
                    self.save_settings()
                self.root.after(0, apply_text)
                print("[+] Daftar grup sekarang tampil dengan nama grup, terurut A-Z. "
                      "Hapus baris grup yang tidak mau dipostingi.")
            except Exception as e:
                print(f"[-] Gagal mengambil nama grup: {e}")
            finally:
                self.root.after(0, lambda: self.set_running(False))

        self.set_running(True)
        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()

    def start(self):
        post = self.post_text.get("1.0", "end").strip()
        groups_text = self.groups_text.get("1.0", "end")
        if not post:
            messagebox.showwarning("Kosong", "Teks postingan belum diisi.")
            return
        if not groups_text.strip():
            messagebox.showwarning("Kosong", "Daftar grup belum diisi.")
            return
        try:
            accounts = bot.parse_session_filenames(self.account.get().strip())
            groups_by_account = bot.parse_groups_by_account(groups_text, accounts)
        except ValueError as e:
            messagebox.showwarning("Daftar grup", str(e))
            return
        self.account.set(", ".join(accounts))
        missing = [a for a in accounts if not os.path.exists(os.path.join(DATA_DIR, a))]
        if missing:
            messagebox.showwarning(
                "Belum login",
                "File sesi belum ada: " + ", ".join(missing) +
                ". Buat sesi login satu per satu untuk tiap akun dulu.")
            return
        error = bot.validate_delays(self.dmin.get(), self.dmax.get(), self.batch.get())
        if error:
            messagebox.showwarning("Jeda", error)
            return
        dmin, dmax = float(self.dmin.get()), float(self.dmax.get())
        batch = float(self.batch.get())

        self.save_settings()
        with open(os.path.join(DATA_DIR, "groups.json"), "w", encoding="utf-8") as f:
            json.dump(
                {name: [{"url": g} for g in links]
                 for name, links in groups_by_account.items()},
                f, indent=2)

        comment = self.comment_text.get("1.0", "end").strip()
        bot.STOP.clear()
        bot.CREATE_SESSION = False
        bot.POST_CONTENT = post
        bot.COMMENT_CONTENT = comment
        bot.AUTO_COMMENT_OWN_POST = bool(comment)
        bot.ACCOUNTS_LIST = accounts
        bot.IMAGE_FILENAMES = list(self.images)
        bot.PER_POST_DELAY_RANGE = (dmin, dmax)
        bot.LOOP_POSTING = self.loop.get()
        bot.PREFER_ANONYMOUS = self.prefer_anonymous.get()
        bot.REQUIRE_ANONYMOUS = self.require_anonymous.get()
        bot.BATCH_DELAY_SECONDS = batch
        bot.AUTO_ADD_GROUPS = False

        def work():
            try:
                bot.FacebookGroupSpam().run()
            except Exception as e:
                print(f"[-] Error: {e}")
            finally:
                print("\n[*] Selesai / berhenti.\n")
                self.root.after(0, lambda: self.set_running(False))

        self.set_running(True)
        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()

    def stop(self):
        bot.STOP.set()
        print("[!] Menghentikan... menunggu langkah saat ini selesai.")

    def on_close(self):
        bot.STOP.set()
        try:
            self.save_settings()
        except Exception:
            pass
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
