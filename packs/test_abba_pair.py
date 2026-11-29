"""The ABBA pair check: pins in the charts' source, abba-pair.json and the app pin must agree (scripts/abba-pair.py)."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("abba_pair", ROOT / "scripts" / "abba-pair.py")
abba = importlib.util.module_from_spec(spec)
spec.loader.exec_module(abba)


class PairCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.pair = json.loads((ROOT / "abba-pair.json").read_text())
        self.sync_text = (ROOT / "scripts" / "sync-agency-addon.py").read_text()
        self.saved = (abba.PAIR, abba.SYNC, abba.app_pin)
        abba.PAIR, abba.SYNC = self.tmp / "pair.json", self.tmp / "sync.py"
        abba.app_pin = lambda: self.pair["app"]

    def tearDown(self):
        abba.PAIR, abba.SYNC, abba.app_pin = self.saved

    def write(self):
        abba.PAIR.write_text(json.dumps(self.pair))
        abba.SYNC.write_text(self.sync_text)

    def test_the_repository_is_in_step(self):
        abba.PAIR, abba.SYNC, abba.app_pin = self.saved
        self.assertEqual(abba.check(), 0)

    def test_a_changed_digest_is_caught(self):
        self.pair["images"]["agency"] = self.pair["images"]["agency"][:-4] + "0000"
        self.write()
        self.assertEqual(abba.check(), 1)

    def test_a_tag_only_reference_is_refused(self):
        self.pair["images"]["agency-feed"] = abba.REGISTRY + "/agency-feed:0.1.2"
        self.write()
        self.assertEqual(abba.check(), 1)

    def test_an_app_pin_ahead_of_the_pair_is_caught(self):
        self.write()
        abba.app_pin = lambda: "v0.10.99"
        self.assertEqual(abba.check(), 1)

    def test_a_pair_ahead_of_the_app_pin_is_caught(self):
        self.pair["app"] = "v0.10.99"
        self.write()
        abba.app_pin = lambda: "v0.10.25"
        self.assertEqual(abba.check(), 1)

    def test_versions_compare_as_numbers(self):
        self.assertGreater(abba.vkey("v0.10.100"), abba.vkey("v0.10.25"))


if __name__ == "__main__":
    unittest.main()
