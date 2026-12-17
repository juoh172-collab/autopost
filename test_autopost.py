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


if __name__ == "__main__":
    unittest.main()
