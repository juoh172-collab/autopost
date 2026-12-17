"""Unit test untuk helper murni di main.py (tanpa browser/Facebook)."""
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
