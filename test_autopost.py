"""Unit test untuk helper murni di main.py (tanpa browser/Facebook)."""
import os
import sys
import types
import unittest

# main.py mengimpor Playwright di level modul; stub agar test bisa jalan
# di mesin tanpa Playwright terpasang.
playwright = types.ModuleType("playwright")
sync_api = types.ModuleType("playwright.sync_api")
sync_api.sync_playwright = lambda: None
playwright.sync_api = sync_api
sys.modules.setdefault("playwright", playwright)
sys.modules.setdefault("playwright.sync_api", sync_api)

import main as bot  # noqa: E402


class SafeSessionFilenameTest(unittest.TestCase):
    def test_adds_extension(self):
        self.assertEqual(bot.safe_session_filename("akun1"), "akun1.json")
        self.assertEqual(bot.safe_session_filename("akun1.json"), "akun1.json")

    def test_rejects_paths_and_unsafe_names(self):
        for name in ("../akun1.json", "folder/akun1.json", "", ".hidden.json", "akun 1.json"):
            with self.assertRaises(ValueError, msg=name):
                bot.safe_session_filename(name)


class ParseSessionFilenamesTest(unittest.TestCase):
    def test_multiple_accounts(self):
        self.assertEqual(
            bot.parse_session_filenames("akun1.json, akun2, akun3.json"),
            ["akun1.json", "akun2.json", "akun3.json"])
        self.assertEqual(
            bot.parse_session_filenames("akun1.json\nakun2.json;akun1.json"),
            ["akun1.json", "akun2.json"])

    def test_rejects_empty_and_paths(self):
        for text in ("", "  ", "../akun1.json, akun2.json"):
            with self.assertRaises(ValueError, msg=text):
                bot.parse_session_filenames(text)


class ParseGroupsByAccountTest(unittest.TestCase):
    ACCOUNTS = ["akun1.json", "akun2.json", "akun3.json"]

    def test_sections_per_account(self):
        text = """[akun1.json]
https://www.facebook.com/groups/111/
https://www.facebook.com/share/g/AAA/
[akun2]
https://www.facebook.com/groups/222/
[akun3.json]
https://www.facebook.com/groups/333/
"""
        result = bot.parse_groups_by_account(text, self.ACCOUNTS)
        self.assertEqual(len(result["akun1.json"]), 2)
        self.assertEqual(result["akun2.json"], ["https://www.facebook.com/groups/222/"])
        self.assertEqual(result["akun3.json"], ["https://www.facebook.com/groups/333/"])

    def test_no_sections_shared_by_all(self):
        result = bot.parse_groups_by_account(
            "https://www.facebook.com/groups/111/", self.ACCOUNTS)
        self.assertTrue(all(len(v) == 1 for v in result.values()))

    def test_rejects_missing_unknown_and_stray(self):
        with self.assertRaises(ValueError):
            bot.parse_groups_by_account("[akun1.json]\nhttps://x/groups/1/", self.ACCOUNTS)
        with self.assertRaises(ValueError):
            bot.parse_groups_by_account("[akun9.json]\nhttps://x/groups/1/", self.ACCOUNTS)
        with self.assertRaises(ValueError):
            bot.parse_groups_by_account(
                "https://x/groups/1/\n[akun1.json]\nhttps://x/groups/2/", self.ACCOUNTS)


class AnonymousLabelTest(unittest.TestCase):
    def test_labels(self):
        for text in ("Posting anonim", "Post anonymously", "Anonymous post",
                     "Posting secara anonim", "Peserta anonim"):
            self.assertTrue(bot.is_anonymous_label(text), text)
        for text in ("Posting", "Kirim", "Foto/video", "", None):
            self.assertFalse(bot.is_anonymous_label(text), text)


class DiscoverGroupsTest(unittest.TestCase):
    def test_extract_group_links(self):
        html = """
        <a href="https://www.facebook.com/groups/123456/">A</a>
        <a href="/groups/jualbelimotor/">B</a>
        <a href="/groups/feed/">feed</a>
        <a href="https://web.facebook.com/groups/123456/discussion">dup</a>
        <a href="/groups/joins/">joins</a>
        """
        self.assertEqual(bot.extract_group_links(html), [
            "https://www.facebook.com/groups/123456/",
            "https://www.facebook.com/groups/jualbelimotor/",
        ])

    def test_merge_groups_text(self):
        text, added = bot.merge_groups_text(
            "[akun1.json]\nhttps://www.facebook.com/groups/111/\n"
            "[akun2.json]\nhttps://www.facebook.com/groups/222/\n",
            "akun1.json",
            ["https://www.facebook.com/groups/111/",
             "https://www.facebook.com/groups/333/"],
            ["akun1.json", "akun2.json"])
        self.assertEqual(added, 1)
        self.assertIn("groups/333", text)
        self.assertIn("groups/222", text)


class GroupNameTest(unittest.TestCase):
    def test_named_line_roundtrip_and_posting_url(self):
        text = ("[akun1.json]\nJual Beli Motor Jakarta | https://www.facebook.com/groups/111/\n"
                "[akun2.json]\nhttps://www.facebook.com/groups/222/\n")
        parsed = bot.parse_groups_by_account(text, ["akun1.json", "akun2.json"])
        self.assertEqual(parsed["akun1.json"], ["https://www.facebook.com/groups/111/"])
        named = bot.parse_named_groups_by_account(text, ["akun1.json", "akun2.json"])
        self.assertEqual(named["akun1.json"][0]["name"], "Jual Beli Motor Jakarta")

    def test_extract_entries_with_names(self):
        html = """
        <a href="/groups/123456/"><span>Jual Beli &amp; Tukar Tambah</span></a>
        <a href="/groups/123456/">Lihat grup</a>
        <a href="/groups/motorbekas/">Motor Bekas Bandung</a>
        """
        entries = bot.extract_group_entries(html)
        self.assertEqual(entries[0]["name"], "Jual Beli & Tukar Tambah")
        self.assertEqual(entries[1]["name"], "Motor Bekas Bandung")

    def test_merge_fills_name_and_sorts(self):
        text, added = bot.merge_groups_text(
            "[akun1.json]\nhttps://www.facebook.com/groups/111/\n",
            "akun1.json",
            [{"name": "Zebra Grup", "url": "https://www.facebook.com/groups/111/"},
             {"name": "Alpha Grup", "url": "https://www.facebook.com/groups/222/"}],
            ["akun1.json"])
        self.assertEqual(added, 1)
        self.assertLess(text.index("Alpha Grup"), text.index("Zebra Grup"))
        self.assertIn("Zebra Grup | https://www.facebook.com/groups/111/", text)

    def test_merge_sequential_accounts_keeps_first(self):
        # Regresi: grup akun1 hilang saat grup akun2 digabungkan karena
        # bagian [akun2.json] masih kosong pada penggabungan pertama.
        accounts = ["akun1.json", "akun2.json"]
        text, _ = bot.merge_groups_text(
            "", "akun1.json",
            [{"name": "Grup Akun Satu", "url": "https://www.facebook.com/groups/111/"}],
            accounts)
        text, _ = bot.merge_groups_text(
            text, "akun2.json",
            [{"name": "Grup Akun Dua", "url": "https://www.facebook.com/groups/222/"}],
            accounts)
        self.assertIn("Grup Akun Satu | https://www.facebook.com/groups/111/", text)
        self.assertIn("Grup Akun Dua | https://www.facebook.com/groups/222/", text)
        self.assertLess(text.index("[akun1.json]"), text.index("Grup Akun Satu"))
        self.assertLess(text.index("Grup Akun Satu"), text.index("[akun2.json]"))

    def test_clean_discovered_name_strips_activity(self):
        self.assertEqual(
            bot.clean_discovered_name(
                "Jual Beli iPhone Ciamis Terakhir aktif beberapa detik yang lalu"),
            "Jual Beli iPhone Ciamis")
        self.assertEqual(
            bot.clean_discovered_name("jual beli Terakhir aktif 8 menit lalu"),
            "jual beli")
        self.assertEqual(
            bot.clean_discovered_name("Forum Motor · 12 rb anggota"),
            "Forum Motor")

    def test_clean_group_name(self):
        self.assertEqual(bot.clean_group_name("Jual Beli Motor | Facebook"),
                         "Jual Beli Motor")
        self.assertEqual(bot.clean_group_name("Facebook"), "")


class FacebookBasesTest(unittest.TestCase):
    def test_default_www_then_web(self):
        old = os.environ.pop("AUTOPOST_FACEBOOK_BASE", None)
        try:
            self.assertEqual(bot.facebook_bases(),
                             ["https://www.facebook.com", "https://web.facebook.com"])
        finally:
            if old is not None:
                os.environ["AUTOPOST_FACEBOOK_BASE"] = old

    def test_env_forces_base(self):
        old = os.environ.get("AUTOPOST_FACEBOOK_BASE")
        os.environ["AUTOPOST_FACEBOOK_BASE"] = "https://www.facebook.com/"
        try:
            self.assertEqual(bot.facebook_bases(), ["https://www.facebook.com"])
        finally:
            if old is None:
                del os.environ["AUTOPOST_FACEBOOK_BASE"]
            else:
                os.environ["AUTOPOST_FACEBOOK_BASE"] = old

    def test_group_url_falls_back_to_web_host(self):
        # Halaman grup (posting/komentar) harus ikut cadangan subdomain,
        # bukan hanya login dan penemuan grup.
        class FakePage:
            def __init__(self):
                self.tried = []

            def goto(self, url, timeout=None, wait_until=None):
                self.tried.append(url)
                if url.startswith("https://www.facebook.com"):
                    raise Exception("net::ERR_CONNECTION_CLOSED")

        old_env = os.environ.pop("AUTOPOST_FACEBOOK_BASE", None)
        old_wait = bot.wait
        bot.wait = lambda seconds: None
        try:
            page = FakePage()
            instance = object.__new__(bot.FacebookGroupSpam)
            opened = instance.goto_facebook_url(
                page, "https://www.facebook.com/groups/123456/?ref=share")
            self.assertEqual(
                opened, "https://web.facebook.com/groups/123456/?ref=share")
            self.assertEqual(page.tried[-1], opened)
        finally:
            bot.wait = old_wait
            if old_env is not None:
                os.environ["AUTOPOST_FACEBOOK_BASE"] = old_env

    def test_create_session_opens_facebook_via_self(self):
        # Regresi: create_new_session sempat memanggil bot.goto_facebook
        # padahal nama bot tidak ada di main.py, jadi Buat Sesi Login
        # langsung NameError sebelum halaman login terbuka.
        import tempfile

        class FakeLocator:
            def count(self):
                return 0

        class FakePage:
            def __init__(self):
                self.opened = []

            def goto(self, url, timeout=None, wait_until=None):
                self.opened.append(url)

            def locator(self, selector):
                return FakeLocator()

        class FakeContext:
            def __init__(self, page):
                self.page = page

            def new_page(self):
                return self.page

            def cookies(self):
                return [{"name": "c_user", "value": "123"}]

            def close(self):
                pass

        class FakeBrowser:
            def __init__(self, context):
                self.context = context

            def new_context(self, **kwargs):
                return self.context

        page = FakePage()
        instance = object.__new__(bot.FacebookGroupSpam)
        instance.browser = FakeBrowser(FakeContext(page))
        old_cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                ok = instance.create_new_session(
                    "akun-test.json", wait_fn=lambda: None)
                self.assertTrue(ok)
                self.assertTrue(os.path.exists("akun-test.json"))
            finally:
                os.chdir(old_cwd)
        self.assertEqual(page.opened, ["https://www.facebook.com/"])


class ValidateDelaysTest(unittest.TestCase):
    def test_valid(self):
        self.assertIsNone(bot.validate_delays(10, 25, 120))
        self.assertIsNone(bot.validate_delays("10", "25", "120"))

    def test_rejects_unsafe(self):
        for args in [(1, 25, 120), (25, 10, 120), (10, 25, 0), (10, 25, -5),
                     ("nan", 25, 120), (10, "inf", 120), (10, 25, "nan"),
                     ("abc", 25, 120)]:
            self.assertIsNotNone(bot.validate_delays(*args), msg=str(args))


class GroupParsingTest(unittest.TestCase):
    def test_extract_group_id(self):
        self.assertEqual(bot.extract_group_id("https://web.facebook.com/groups/123456/"), "123456")
        self.assertEqual(bot.extract_group_id("facebook.com/groups/grup.saya?ref=share"), "grup.saya")
        self.assertEqual(bot.extract_group_id("123456"), "123456")
        self.assertEqual(bot.extract_group_id("https://web.facebook.com/profile.php?id=1"), "")
        self.assertEqual(bot.extract_group_id(""), "")
        self.assertEqual(bot.extract_group_id(123456), "")

    def test_normalize_groups_dedup_and_skip_invalid(self):
        groups = bot.normalize_groups([
            {"url": "https://web.facebook.com/groups/111/"},
            {"username": "111"},
            "222",
            {"url": ""},
            333,
            {"username": "", "url": "https://web.facebook.com/groups/444/"},
        ])
        self.assertEqual([g["username"] for g in groups], ["111", "222", "444"])

    def test_share_links(self):
        target = bot.parse_group_target("https://www.facebook.com/share/g/1ADAoYg6BF/")
        self.assertEqual(target["url"], "https://www.facebook.com/share/g/1ADAoYg6BF/")
        groups = bot.normalize_groups([
            "https://www.facebook.com/share/g/1ADAoYg6BF/",
            "https://www.facebook.com/share/g/1ADAoYg6BF/",
            "https://www.facebook.com/share/g/1QSAsQuANG/",
        ])
        self.assertEqual(len(groups), 2)

    def test_normalize_groups_rejects_non_list(self):
        with self.assertRaises(ValueError):
            bot.normalize_groups({"url": "111"})


class PendingCommentsTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "pending_comments.json")

    def test_add_load_dedup_remove_clear(self):
        entry = bot.add_pending_comment(
            "akun1.json", "https://www.facebook.com/groups/111/",
            "Grup Uji", "Halo", "Komentar saya", anonymous=True, path=self.path)
        again = bot.add_pending_comment(
            "akun1.json", "https://www.facebook.com/groups/111/",
            "Grup Uji", "Halo", "Komentar saya", anonymous=True, path=self.path)
        self.assertEqual(entry["id"], again["id"])
        loaded = bot.load_pending_comments(self.path)
        self.assertEqual(len(loaded), 1)
        self.assertTrue(loaded[0]["anonymous"])
        self.assertIn("akun1.json", bot.format_pending_line(loaded[0]))
        self.assertEqual(bot.remove_pending_comment(entry["id"], self.path), [])
        bot.add_pending_comment("akun2.json", "https://www.facebook.com/groups/222/",
                                "", "Halo", "Komentar", path=self.path)
        self.assertEqual(bot.clear_pending_comments(self.path), [])

    def test_prune_after_three_days(self):
        from datetime import datetime, timedelta, timezone
        now = datetime(2026, 12, 20, tzinfo=timezone.utc)
        old = {"id": "old", "account": "akun1.json", "group_url": "x",
               "comment": "c", "posted_at": (now - timedelta(days=4)).isoformat()}
        fresh = {"id": "fresh", "account": "akun1.json", "group_url": "x",
                 "comment": "c", "posted_at": (now - timedelta(days=2)).isoformat()}
        kept, dropped = bot.prune_pending_comments([old, fresh], now=now)
        self.assertEqual([e["id"] for e in kept], ["fresh"])
        self.assertEqual([e["id"] for e in dropped], ["old"])

    def test_broken_file_is_empty_queue(self):
        with open(self.path, "w") as f:
            f.write("bukan json")
        self.assertEqual(bot.load_pending_comments(self.path), [])


class ArticleAgeTest(unittest.TestCase):
    def test_relative_times(self):
        self.assertEqual(bot.parse_article_age_minutes("Peserta anonim · Baru saja"), 0)
        self.assertEqual(bot.parse_article_age_minutes("5 mnt"), 5)
        self.assertEqual(bot.parse_article_age_minutes("2 jam"), 120)
        self.assertEqual(bot.parse_article_age_minutes("Kemarin"), 1440)
        self.assertEqual(bot.parse_article_age_minutes("3 hari"), 4320)
        self.assertIsNone(bot.parse_article_age_minutes("tidak ada waktu"))


class GroupEntriesTest(unittest.TestCase):
    def test_new_groups_unchecked_existing_keeps_selection(self):
        existing = [{"name": "", "url": "https://www.facebook.com/groups/111/",
                     "selected": True}]
        discovered = [
            {"name": "Grup Satu", "url": "https://www.facebook.com/groups/111/"},
            {"name": "Grup Dua", "url": "https://www.facebook.com/groups/222/"},
        ]
        merged, added = bot.merge_group_entries(existing, discovered)
        self.assertEqual(added, 1)
        by_url = {e["url"]: e for e in merged}
        self.assertTrue(by_url["https://www.facebook.com/groups/111/"]["selected"])
        self.assertEqual(by_url["https://www.facebook.com/groups/111/"]["name"], "Grup Satu")
        self.assertFalse(by_url["https://www.facebook.com/groups/222/"]["selected"])
        self.assertEqual(bot.selected_group_urls(merged),
                         ["https://www.facebook.com/groups/111/"])


if __name__ == "__main__":
    unittest.main()
