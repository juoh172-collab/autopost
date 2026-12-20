import json
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext

# Semua data (cookie, daftar grup, pengaturan) disimpan di folder ini
DATA_DIR = os.path.join(os.path.expanduser("~"), "AutoPostFB")
os.makedirs(DATA_DIR, exist_ok=True)
os.chdir(DATA_DIR)

import main as bot  # noqa: E402

SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")

# Tema biru dengan background hitam (pilihan pengguna 2026-12-20).
BG = "#000000"
CARD = "#0b1220"
CARD2 = "#050a14"
BORDER = "#173a66"
TEXT = "#e8f1ff"
MUTED = "#8fb8e8"
BLUE = "#1877f2"
BLUE_LIGHT = "#5ea9ff"
FONT = ("Helvetica", 11)
FONT_BOLD = ("Helvetica", 11, "bold")
FONT_TITLE = ("Helvetica", 11, "bold")
FONT_SMALL = ("Helvetica", 11)


class QueueWriter:
    def __init__(self, q):
        self.q = q

    def write(self, text):
        if text:
            self.q.put(text)

    def flush(self):
        pass


def card(parent, title):
    """Satu kartu bagian: latar gelap kebiruan, judul biru."""
    outer = tk.Frame(parent, bg=CARD, highlightbackground=BORDER,
                     highlightthickness=1)
    outer.pack(fill="x", padx=8, pady=3)
    tk.Label(outer, text=title, bg=CARD, fg=BLUE_LIGHT,
             font=FONT_TITLE).pack(anchor="w", padx=10, pady=(8, 2))
    body = tk.Frame(outer, bg=CARD)
    body.pack(fill="x", padx=10, pady=(0, 6))
    return body


class DarkButton(tk.Label):
    """Tombol dari Label: tombol Tkinter bawaan macOS (Aqua) mengabaikan
    warna latar, sehingga tombol putih dengan teks putih tidak terbaca
    (terbukti dari screenshot pengguna 2026-12-20). Label menghormati
    warna tema biru-hitam."""

    def __init__(self, parent, text, command, primary=False, active=False):
        self._command = command
        self._enabled = True
        self._primary = primary
        self._active = active
        super().__init__(
            parent, text=text, font=FONT_BOLD if (primary or active) else FONT,
            padx=12, pady=5, cursor="hand2",
            highlightbackground=BORDER, highlightthickness=1)
        self._paint()
        self.bind("<Button-1>", self._click)
        self.bind("<Enter>", lambda e: self._paint(hover=True))
        self.bind("<Leave>", lambda e: self._paint())

    def _paint(self, hover=False):
        if not self._enabled:
            bg, fg = "#101827", "#5b718f"
        elif self._primary or self._active:
            bg, fg = ("#2f9bff" if hover else BLUE), "#ffffff"
        else:
            bg, fg = ("#12325e" if hover else "#0b1a30"), TEXT
        super().configure(bg=bg, fg=fg)

    def _click(self, _event):
        if self._enabled and self._command:
            self._command()

    def configure(self, **kw):
        state = kw.pop("state", None)
        if state is not None:
            self._enabled = state != "disabled"
            self._paint()
        if kw:
            super().configure(**kw)

    config = configure


def button(parent, text, command, primary=False):
    return DarkButton(parent, text, command, primary=primary)


def entry(parent, variable, width=20):
    return tk.Entry(parent, textvariable=variable, width=width, font=FONT,
                    bg=CARD2, fg=TEXT, insertbackground=TEXT,
                    highlightbackground=BORDER, highlightthickness=1,
                    relief="flat")


def label(parent, text, muted=False):
    return tk.Label(parent, text=text, bg=CARD,
                    fg=MUTED if muted else TEXT, font=FONT)


def check(parent, text, variable, command=None):
    return tk.Checkbutton(
        parent, text=text, variable=variable, command=command, font=FONT,
        bg=CARD, fg=TEXT, selectcolor=BLUE, activebackground=CARD,
        activeforeground=TEXT, highlightthickness=0)


def text_box(parent, height):
    return scrolledtext.ScrolledText(
        parent, height=height, wrap="word", font=FONT, bg=CARD2, fg=TEXT,
        insertbackground=TEXT, highlightbackground=BORDER,
        highlightthickness=1, relief="flat")


class App:
    def __init__(self, root):
        self.root = root
        root.title("AutoPost FB")
        root.geometry("920x880")
        root.configure(bg=BG)
        self.log_q = queue.Queue()
        self.thread = None
        self.images = []
        self.pending_ids = []
        # Daftar grup per akun: {akun: [{name, url, selected}]}
        self.group_entries = {}
        self.group_vars = {}          # (akun, url) -> BooleanVar
        self.active_tab = None        # nama akun atau "Semua akun"

        sys.stdout = QueueWriter(self.log_q)
        sys.stderr = QueueWriter(self.log_q)

        # Seluruh isi jendela bisa di-scroll agar Log tetap terjangkau.
        canvas = tk.Canvas(root, bg=BG, highlightthickness=0)
        scrollbar = tk.Scrollbar(root, orient="vertical", command=canvas.yview,
                                 bg=CARD, troughcolor=BG)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        frm = tk.Frame(canvas, bg=BG)
        window_id = canvas.create_window((0, 0), window=frm, anchor="nw")
        frm.bind("<Configure>", lambda e: canvas.configure(
            scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(
            window_id, width=e.width))

        def on_mousewheel(event):
            step = -1 if event.delta > 0 else 1
            canvas.yview_scroll(step * max(1, abs(event.delta) // 120), "units")
        canvas.bind_all("<MouseWheel>", on_mousewheel)
        self.canvas = canvas

        # Judul
        head = tk.Frame(frm, bg=BG)
        head.pack(fill="x", padx=12, pady=(10, 2))
        tk.Label(head, text="AutoPost", bg=BG, fg="#ffffff",
                 font=("Helvetica", 16, "bold")).pack(side="left")
        tk.Label(head, text=" FB", bg=BG, fg="#2f9bff",
                 font=("Helvetica", 16, "bold")).pack(side="left")
        self.status_label = tk.Label(head, text="● Siap", bg=BG, fg=MUTED,
                                     font=FONT)
        self.status_label.pack(side="right")

        # 1 · Akun + Pengaturan berdampingan
        top = tk.Frame(frm, bg=BG)
        top.pack(fill="x")
        left = tk.Frame(top, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        right = tk.Frame(top, bg=BG)
        right.pack(side="left", fill="both", expand=True)

        body = card(left, "1 · AKUN")
        label(body, "Nama file sesi (pisahkan dengan koma):", muted=True).pack(anchor="w")
        self.account = tk.StringVar(value="akun1.json")
        entry(body, self.account, width=34).pack(fill="x", pady=4)
        button(body, "Buat Sesi Login", self.create_session).pack(anchor="w", pady=2)

        body = card(right, "PENGATURAN")
        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x")
        label(row, "Jeda antar grup (detik):").pack(side="left")
        self.dmin = tk.StringVar(value="10")
        self.dmax = tk.StringVar(value="25")
        entry(row, self.dmin, width=5).pack(side="left", padx=4)
        label(row, "s/d").pack(side="left")
        entry(row, self.dmax, width=5).pack(side="left", padx=4)
        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=2)
        label(row, "Jeda putaran (detik):").pack(side="left")
        self.batch = tk.StringVar(value="60")
        entry(row, self.batch, width=6).pack(side="left", padx=4)
        self.loop = tk.BooleanVar(value=False)
        check(row, "Ulangi terus", self.loop).pack(side="left", padx=8)
        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x")
        self.prefer_anonymous = tk.BooleanVar(value=True)
        self.require_anonymous = tk.BooleanVar(value=False)
        check(row, "Utamakan anonim", self.prefer_anonymous).pack(side="left")
        check(row, "Wajib anonim", self.require_anonymous).pack(side="left", padx=8)

        # 2 · Konten: teks dan komentar berdampingan agar hemat tinggi
        body = card(frm, "2 · KONTEN")
        cols = tk.Frame(body, bg=CARD)
        cols.pack(fill="x")
        col = tk.Frame(cols, bg=CARD)
        col.pack(side="left", fill="both", expand=True, padx=(0, 6))
        label(col, "Teks postingan", muted=True).pack(anchor="w")
        self.post_text = text_box(col, height=4)
        self.post_text.pack(fill="x", pady=2)
        col = tk.Frame(cols, bg=CARD)
        col.pack(side="left", fill="both", expand=True)
        label(col, "Komentar penjelasan (kosongkan jika tidak dipakai)",
              muted=True).pack(anchor="w")
        self.comment_text = text_box(col, height=4)
        self.comment_text.pack(fill="x", pady=2)
        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=(4, 0))
        label(row, "Foto:", muted=True).pack(side="left")
        self.img_list = tk.Listbox(row, height=1, font=FONT_SMALL, bg=CARD2,
                                   fg=TEXT, highlightbackground=BORDER,
                                   highlightthickness=1, relief="flat",
                                   selectbackground=BLUE)
        self.img_list.pack(side="left", fill="x", expand=True, padx=6)
        button(row, "+ Tambah foto", self.add_images).pack(side="left")
        button(row, "Hapus foto", self.remove_image).pack(side="left", padx=6)

        # 3 · Grup Tujuan lebar penuh, tab per akun + centang
        body = card(frm, "3 · GRUP TUJUAN")
        label(body, "Hanya grup tercentang yang dipostingi. "
                    "Grup baru hasil penemuan tampil belum tercentang.",
              muted=True).pack(anchor="w")
        self.group_search = tk.StringVar()
        self.group_search.trace_add("write", lambda *a: self.render_groups())
        search = entry(body, self.group_search, width=40)
        search.pack(fill="x", pady=3)
        self.tabs_frame = tk.Frame(body, bg=CARD)
        self.tabs_frame.pack(fill="x")
        # Daftar grup dengan scroll sendiri agar tidak memenuhi jendela.
        list_wrap = tk.Frame(body, bg=CARD2, highlightbackground=BORDER,
                             highlightthickness=1)
        list_wrap.pack(fill="x", pady=3)
        self.groups_canvas = tk.Canvas(list_wrap, bg=CARD2, height=150,
                                       highlightthickness=0)
        gscroll = tk.Scrollbar(list_wrap, orient="vertical",
                               command=self.groups_canvas.yview,
                               bg=CARD, troughcolor=CARD2)
        self.groups_canvas.configure(yscrollcommand=gscroll.set)
        gscroll.pack(side="right", fill="y")
        self.groups_canvas.pack(side="left", fill="both", expand=True)
        self.groups_frame = tk.Frame(self.groups_canvas, bg=CARD2)
        self.groups_window = self.groups_canvas.create_window(
            (0, 0), window=self.groups_frame, anchor="nw")
        self.groups_frame.bind("<Configure>", lambda e: self.groups_canvas.configure(
            scrollregion=self.groups_canvas.bbox("all")))
        self.groups_canvas.bind("<Configure>", lambda e: self.groups_canvas.itemconfigure(
            self.groups_window, width=e.width))
        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x")
        button(row, "Centang semua", lambda: self.set_all_checked(True)).pack(side="left")
        button(row, "Hilangkan centang",
               lambda: self.set_all_checked(False)).pack(side="left", padx=6)
        self.groups_count = label(row, "", muted=True)
        self.groups_count.pack(side="right")
        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=(8, 0))
        button(row, "Ambil grup yang diikuti tiap akun",
               lambda: self.discover("joined")).pack(side="left")
        button(row, "Ubah link jadi nama grup",
               self.resolve_names).pack(side="left", padx=6)
        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=(6, 0))
        label(row, "Kata kunci:").pack(side="left")
        self.group_keyword = tk.StringVar()
        entry(row, self.group_keyword, width=22).pack(side="left", padx=4)
        button(row, "Cari grup", lambda: self.discover("search")).pack(side="left")
        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=(6, 0))
        label(row, "Tambah link grup manual:").pack(side="left")
        self.manual_group = tk.StringVar()
        entry(row, self.manual_group, width=34).pack(side="left", padx=4)
        button(row, "Tambah", self.add_manual_group).pack(side="left")

        # 4 · Komentar pending + Log berdampingan
        bottom = tk.Frame(frm, bg=BG)
        bottom.pack(fill="x")
        left = tk.Frame(bottom, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        right = tk.Frame(bottom, bg=BG)
        right.pack(side="left", fill="both", expand=True)
        body = card(left, "4 · KOMENTAR PENDING")
        self.pending_list = tk.Listbox(body, height=3, font=FONT_SMALL,
                                       bg=CARD2, fg=TEXT,
                                       highlightbackground=BORDER,
                                       highlightthickness=1, relief="flat",
                                       selectbackground=BLUE)
        self.pending_list.pack(fill="x", pady=2)
        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=(4, 0))
        button(row, "Cek pending", self.check_pending).pack(side="left")
        button(row, "Hapus item", self.remove_pending).pack(side="left", padx=6)
        button(row, "Hapus semua", self.clear_pending).pack(side="left")
        body = card(right, "LOG")
        self.log = scrolledtext.ScrolledText(
            body, height=4, wrap="word", font=("Menlo", 10), bg=CARD2,
            fg="#9fd0ff", insertbackground=TEXT, highlightbackground=BORDER,
            highlightthickness=1, relief="flat", state="disabled")
        self.log.pack(fill="x", pady=2)
        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=(4, 0))
        self.start_btn = button(row, "▶ Mulai", self.start, primary=True)
        self.start_btn.pack(side="left")
        self.stop_btn = button(row, "■ Berhenti", self.stop)
        self.stop_btn.pack(side="left", padx=8)
        self.stop_btn.configure(state="disabled")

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

    def accounts(self):
        return bot.parse_session_filenames(self.account.get().strip() or "akun1.json")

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

    # ---------- daftar grup: tab + centang ----------
    def sync_group_selection(self):
        for account, entries in self.group_entries.items():
            for e in entries:
                var = self.group_vars.get((account, e["url"]))
                if var is not None:
                    e["selected"] = bool(var.get())

    def ensure_account_tabs(self):
        try:
            accounts = self.accounts()
        except ValueError:
            accounts = []
        for account in accounts:
            self.group_entries.setdefault(account, [])
        return accounts

    def rebuild_tabs(self):
        accounts = self.ensure_account_tabs()
        for child in self.tabs_frame.winfo_children():
            child.destroy()
        tabs = accounts + ["Semua akun"]
        if self.active_tab not in tabs:
            self.active_tab = tabs[0] if tabs else None
        for tab in tabs:
            active = tab == self.active_tab
            btn = DarkButton(self.tabs_frame, tab,
                             lambda t=tab: self.switch_tab(t), active=active)
            btn.pack(side="left", padx=(0, 6), pady=2)

    def switch_tab(self, tab):
        self.sync_group_selection()
        self.active_tab = tab
        self.rebuild_tabs()
        self.render_groups()

    def visible_entries(self):
        """[(akun, entry)] untuk tab aktif, tersaring kotak pencarian."""
        query = self.group_search.get().strip().lower()
        result = []
        accounts = (self.ensure_account_tabs() if self.active_tab == "Semua akun"
                    else [self.active_tab] if self.active_tab else [])
        for account in accounts:
            for e in self.group_entries.get(account, []):
                if query and query not in (e["name"] or "").lower() \
                        and query not in e["url"].lower():
                    continue
                result.append((account, e))
        return result

    def render_groups(self):
        if not hasattr(self, "groups_frame"):
            return
        self.sync_group_selection()
        for child in self.groups_frame.winfo_children():
            child.destroy()
        visible = self.visible_entries()
        if not visible:
            tk.Label(self.groups_frame,
                     text="(tidak ada grup di tab ini — klik "
                          "'Ambil grup yang diikuti tiap akun')",
                     bg=CARD2, fg=MUTED, font=FONT).pack(anchor="w", padx=10, pady=8)
        for account, e in visible:
            var = self.group_vars.get((account, e["url"]))
            if var is None:
                var = tk.BooleanVar(value=bool(e.get("selected")))
                self.group_vars[(account, e["url"])] = var
            else:
                var.set(bool(e.get("selected")))
            row = tk.Frame(self.groups_frame, bg=CARD2)
            row.pack(fill="x", padx=6, pady=2)
            tk.Checkbutton(row, variable=var, command=self.on_group_toggle,
                           bg=CARD2, selectcolor=BLUE,
                           activebackground=CARD2,
                           highlightthickness=0).pack(side="left")
            texts = tk.Frame(row, bg=CARD2)
            texts.pack(side="left", fill="x", expand=True)
            title = e["name"] or e["url"]
            if self.active_tab == "Semua akun":
                title = f"{title}  ·  {account}"
            tk.Label(texts, text=title, bg=CARD2, fg=TEXT, font=FONT,
                     anchor="w").pack(fill="x")
            tk.Label(texts, text=e["url"], bg=CARD2, fg=MUTED,
                     font=FONT_SMALL, anchor="w").pack(fill="x")
        self.update_groups_count()

    def update_groups_count(self):
        self.sync_group_selection()
        accounts = (self.ensure_account_tabs() if self.active_tab == "Semua akun"
                    else [self.active_tab] if self.active_tab else [])
        total = sum(len(self.group_entries.get(a, [])) for a in accounts)
        chosen = sum(len(bot.selected_group_urls(self.group_entries.get(a, [])))
                     for a in accounts)
        self.groups_count.configure(text=f"{chosen} dari {total} grup tercentang")

    def on_group_toggle(self):
        self.sync_group_selection()
        self.update_groups_count()
        self.save_settings()

    def set_all_checked(self, value):
        for account, e in self.visible_entries():
            e["selected"] = value
            var = self.group_vars.get((account, e["url"]))
            if var is not None:
                var.set(value)
        self.render_groups()
        self.save_settings()

    def add_manual_group(self):
        raw = self.manual_group.get().strip()
        if not raw:
            return
        target = bot.parse_group_target(raw)
        if not target:
            messagebox.showwarning("Link grup", "Link grup tidak valid.")
            return
        accounts = self.ensure_account_tabs()
        account = self.active_tab if self.active_tab in accounts else (
            accounts[0] if accounts else None)
        if not account:
            messagebox.showwarning("Akun", "Isi nama file sesi dulu.")
            return
        merged, added = bot.merge_group_entries(
            self.group_entries.get(account, []),
            [{"name": "", "url": target["url"]}])
        # Grup yang ditambah manual langsung tercentang: pengguna memang
        # sengaja menambahkannya untuk dipostingi.
        for e in merged:
            if e["url"] == target["url"]:
                e["selected"] = True
        self.group_entries[account] = merged
        self.manual_group.set("")
        self.active_tab = account
        self.rebuild_tabs()
        self.render_groups()
        self.save_settings()
        print(f"[*] Grup ditambahkan ke {account}: {target['url']}"
              if added else f"[*] Grup sudah ada di {account}.")

    # ---------- pengaturan ----------
    def save_settings(self):
        self.sync_group_selection()
        selected_text = {}
        for account, entries in self.group_entries.items():
            selected_text[account] = [
                {"name": e["name"], "url": e["url"]}
                for e in entries if e.get("selected")]
        data = {
            "account": self.account.get(),
            "post": self.post_text.get("1.0", "end").strip(),
            "comment": self.comment_text.get("1.0", "end").strip(),
            "images": self.images,
            "group_entries": self.group_entries,
            # Format teks lama (hanya grup tercentang) untuk kompatibilitas.
            "groups": bot.format_groups_text(
                {a: v for a, v in selected_text.items()},
                list(selected_text.keys())) if selected_text else "",
            "dmin": self.dmin.get(), "dmax": self.dmax.get(),
            "batch": self.batch.get(), "loop": self.loop.get(),
            "prefer_anonymous": self.prefer_anonymous.get(),
            "require_anonymous": self.require_anonymous.get(),
        }
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def load_settings(self):
        d = {}
        if os.path.exists(SETTINGS_FILE):
            try:
                with open(SETTINGS_FILE, encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    d = loaded
            except Exception:
                d = {}
        self.account.set(d.get("account", "akun1.json"))
        self.post_text.insert("1.0", d.get("post", ""))
        self.comment_text.insert("1.0", d.get("comment", ""))
        images = d.get("images", [])
        for p in images if isinstance(images, list) else []:
            if isinstance(p, str) and os.path.exists(p):
                self.images.append(p)
                self.img_list.insert("end", p)
        self.dmin.set(str(d.get("dmin", "10")))
        self.dmax.set(str(d.get("dmax", "25")))
        self.batch.set(str(d.get("batch", "60")))
        self.loop.set(d.get("loop") is True)
        self.prefer_anonymous.set(d.get("prefer_anonymous") is not False)
        self.require_anonymous.set(d.get("require_anonymous") is True)

        entries = d.get("group_entries")
        if isinstance(entries, dict) and entries:
            for account, items in entries.items():
                try:
                    name = bot.safe_session_filename(account)
                except ValueError:
                    continue
                merged, _ = bot.merge_group_entries([], [])
                merged = []
                for item in items if isinstance(items, list) else []:
                    if isinstance(item, dict) and item.get("url"):
                        merged.append({
                            "name": str(item.get("name") or ""),
                            "url": str(item["url"]),
                            "selected": item.get("selected") is True})
                self.group_entries[name] = merged
        elif d.get("groups"):
            # Migrasi daftar teks lama: grup yang dulu ada di daftar
            # berarti memang mau dipostingi, jadi tampil tercentang.
            try:
                accounts = self.accounts()
                sections = bot.parse_named_groups_by_account(d["groups"], accounts)
                for account, items in sections.items():
                    self.group_entries[account] = [
                        {"name": e["name"], "url": e["url"], "selected": True}
                        for e in items]
            except ValueError:
                pass
        self.rebuild_tabs()
        self.render_groups()

    def set_running(self, running):
        self.start_btn.configure(state="disabled" if running else "normal")
        self.stop_btn.configure(state="normal" if running else "disabled")
        self.status_label.configure(text="● Berjalan…" if running else "● Siap")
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
            names = self.accounts()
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
            accounts = self.accounts()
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
        self.sync_group_selection()
        current = {a: list(self.group_entries.get(a, [])) for a in accounts}

        def work():
            try:
                targets = accounts if mode == "joined" else accounts[:1]
                for account in targets:
                    entries = bot.discover_groups(account, mode=mode, keyword=keyword)
                    merged, added = bot.merge_group_entries(
                        current.get(account, []), entries)
                    current[account] = merged
                    print(f"[+] {account}: ditemukan {len(entries)} grup, "
                          f"{added} baru ditambahkan (belum tercentang).")
                    if not entries:
                        print(f"[!] {account}: tidak ada grup yang ditemukan. Akun ini "
                              "mungkin belum mengikuti grup, atau sesinya perlu dibuat ulang.")
                if mode == "search":
                    print("[!] Hasil pencarian adalah kandidat. Gabung grupnya manual dulu; "
                          "aplikasi tidak mengklik Gabung dan grup yang belum diikuti "
                          "akan dilewati saat posting.")

                def apply_entries():
                    for account, merged in current.items():
                        self.group_entries[account] = merged
                    self.group_vars = {
                        k: v for k, v in self.group_vars.items()
                        if any(e["url"] == k[1]
                               for e in self.group_entries.get(k[0], []))}
                    self.rebuild_tabs()
                    self.render_groups()
                    self.save_settings()
                self.root.after(0, apply_entries)
            except Exception as e:
                print(f"[-] Gagal menemukan grup: {e}")
            finally:
                self.root.after(0, lambda: self.set_running(False))

        self.set_running(True)
        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()

    def resolve_names(self):
        """Kunjungi link grup tanpa nama dan isi nama grupnya."""
        if self.thread and self.thread.is_alive():
            messagebox.showwarning("Sedang berjalan", "Tunggu proses saat ini selesai.")
            return
        try:
            accounts = self.accounts()
        except ValueError as e:
            messagebox.showwarning("Nama file sesi", str(e))
            return
        missing = [a for a in accounts if not os.path.exists(os.path.join(DATA_DIR, a))]
        if missing:
            messagebox.showwarning("Belum login", "File sesi belum ada: " + ", ".join(missing))
            return
        self.sync_group_selection()
        current = {a: [dict(e) for e in self.group_entries.get(a, [])]
                   for a in accounts}

        def work():
            try:
                for account in accounts:
                    unnamed = [e["url"] for e in current[account] if not e["name"]]
                    if not unnamed:
                        continue
                    print(f"[*] {account}: mengambil nama {len(unnamed)} grup...")
                    resolved = bot.resolve_group_names(account, unnamed)
                    by_url = {e["url"]: e for e in resolved}
                    for e in current[account]:
                        if not e["name"] and by_url.get(e["url"], {}).get("name"):
                            e["name"] = by_url[e["url"]]["name"]
                            e["url"] = by_url[e["url"]]["url"]

                def apply_entries():
                    for account, items in current.items():
                        self.group_entries[account] = items
                    self.rebuild_tabs()
                    self.render_groups()
                    self.save_settings()
                self.root.after(0, apply_entries)
                print("[+] Nama grup sudah dilengkapi. Centang grup yang mau dipostingi.")
            except Exception as e:
                print(f"[-] Gagal mengambil nama grup: {e}")
            finally:
                self.root.after(0, lambda: self.set_running(False))

        self.set_running(True)
        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()

    def start(self):
        post = self.post_text.get("1.0", "end").strip()
        if not post:
            messagebox.showwarning("Kosong", "Teks postingan belum diisi.")
            return
        try:
            accounts = self.accounts()
        except ValueError as e:
            messagebox.showwarning("Nama file sesi", str(e))
            return
        self.account.set(", ".join(accounts))
        self.sync_group_selection()
        groups_by_account = {
            account: [{"name": e["name"], "url": e["url"]}
                      for e in self.group_entries.get(account, [])
                      if e.get("selected")]
            for account in accounts}
        if not any(groups_by_account.values()):
            messagebox.showwarning(
                "Grup Tujuan",
                "Belum ada grup tercentang. Centang grup yang mau dipostingi "
                "di tab akunnya dulu.")
            return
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
            json.dump(groups_by_account, f, indent=2)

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
