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
        self.sync_text = (ROOT / "scripts" / "sync-abba-addon.py").read_text()
        self.saved = (abba.PAIR, abba.SYNC, abba.app_pin)
        abba.PAIR, abba.SYNC = self.tmp / "pair.json", self.tmp / "sync.py"
        abba.app_pin = lambda: self.pair["app"]

    def tearDown(self):
        abba.PAIR, abba.SYNC, abba.app_pin = self.saved

    def write(self):
        abba.PAIR.write_text(json.dumps(self.pair))
        abba.SYNC.write_text(self.sync_text)

    def newer(self):
        """An app pin one patch past the repository's own pair, whatever release that pair is for."""
        major, minor, patch = abba.vkey(self.pair["app"])[:3]
        return "v%d.%d.%d" % (major, minor, patch + 1)

    def test_the_repository_is_in_step(self):
        abba.PAIR, abba.SYNC, abba.app_pin = self.saved
        self.assertEqual(abba.check(), 0)

    def test_a_changed_digest_is_caught(self):
        self.pair["images"]["abba"] = self.pair["images"]["abba"][:-4] + "0000"
        self.write()
        self.assertEqual(abba.check(), 1)

    def test_a_tag_only_reference_is_refused(self):
        self.pair["images"]["abba-feeds"] = abba.REGISTRY + "/abba-feeds:0.1.2"
        self.write()
        self.assertEqual(abba.check(), 1)

    def test_an_app_pin_ahead_of_the_pair_is_caught(self):
        self.write()
        abba.app_pin = self.newer
        self.assertEqual(abba.check(), 1)

    def test_a_pair_ahead_of_the_app_pin_is_caught(self):
        self.pair["app"] = "v0.10.99"
        self.write()
        abba.app_pin = lambda: "v0.10.25"
        self.assertEqual(abba.check(), 1)

    def test_pin_refuses_a_bad_version_or_name_before_any_lookup(self):
        for bad in ("0.10", "v0.10.25", "0.10.25-rc"):
            with self.assertRaises(SystemExit): abba.pin(bad)
        with self.assertRaises(SystemExit): abba.pin("0.10.25-rc.1", ["not-an-image"])

    def test_the_reference_accepts_a_release_candidate_tag(self):
        self.assertTrue(abba.REF.match(abba.REGISTRY + "/abba:0.10.25-rc.1@sha256:" + "a" * 64))

    def test_the_pins_pr_may_merge_first_so_behind_is_only_a_warning_there(self):
        self.write(); abba.app_pin = self.newer
        self.assertEqual(abba.check(warn_if_behind=True), 0)
        self.assertEqual(abba.check(), 1)

    def test_a_warning_never_hides_a_real_mismatch(self):
        self.pair["images"]["abba"] = self.pair["images"]["abba"][:-4] + "0000"; self.write(); abba.app_pin = self.newer
        self.assertEqual(abba.check(warn_if_behind=True), 1)

    def test_require_verified_needs_an_entry_for_exactly_the_pinned_images(self):
        self.write()
        self.assertEqual(abba.check(require_verified=True), 0)                       # the repository's own pair is recorded as verified
        self.pair["verified"] = []; self.write(); self.assertEqual(abba.check(require_verified=True), 1)
        digests = {n: r.split("@")[-1] for n, r in self.pair["images"].items()}
        self.pair["verified"] = [{"images": dict(digests, abba="sha256:" + "0" * 64)}]; self.write(); self.assertEqual(abba.check(require_verified=True), 1)
        self.pair["verified"] = [{"images": digests}]; self.write(); self.assertEqual(abba.check(require_verified=True), 0)

    def test_versions_compare_as_numbers(self):
        self.assertGreater(abba.vkey("v0.10.100"), abba.vkey("v0.10.25"))


if __name__ == "__main__":
    unittest.main()
