"""Tests for the ACME estate model. Run: python3 -m unittest demos/acme-estate/test_acme.py (no database needed)."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import generate  # noqa: E402

# sha256 of JSON.stringify(estate) from ThinkingSenseWebPages content/estate.ts (seed 20261204), taken on 2026-12-05 by running that file
# under node. If the website's generator changes, re-run it there and update this; ACME must stay the same firm as /estate-wide.
WEBSITE_FINGERPRINT = "2a812e74f72a967071e5ecaa0c8daba97b13b3c6afcda36ab5645f10d83f4b02"


class WebsiteParity(unittest.TestCase):
    def test_same_services_as_the_website(self):
        self.assertEqual(generate.website_fingerprint(generate.website_services()), WEBSITE_FINGERPRINT)

    def test_mulberry32_matches_javascript(self):
        # first values of the website's rng(20261204), from node
        r = generate.mulberry32(20261204)
        self.assertEqual([r() for _ in range(3)], [0.4829531970899552, 0.6374676111154258, 0.3480414592195302])

    def test_headline_numbers(self):
        m = generate.build()
        self.assertEqual(len(m["services"]), 1240)
        self.assertEqual(len(m["tests"]), 18600)
        self.assertEqual(len({t[2] for t in m["tests"]}), 14)
        share = sum(s["important"] for s in m["services"]) / 1240
        self.assertTrue(0.2 < share < 0.25, share)  # "about 22% marked important"

    def test_latest_control_result_agrees_with_the_website(self):
        m = generate.build()
        latest = {}
        for s, c, _src, days, res in m["tests"]:
            if (s, c) not in latest or days < latest[(s, c)][0]:
                latest[(s, c)] = (days, res)
        for s in m["services"]:
            failing = {c for c in generate.CONTROLS if latest[(s["id"], c)][1] == "fail"}
            self.assertEqual(failing, {s["controlFailing"]} if s["controlFailing"] else set(), s["id"])


class Seed(unittest.TestCase):
    def test_seed_file_is_current(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "seed.sql"
            out.write_text(generate.render(generate.build()))
            self.assertEqual(out.read_text(), (HERE / "seed-acme-postgres.sql").read_text(),
                             "seed-acme-postgres.sql is stale: run python3 demos/acme-estate/generate.py")

    def test_no_real_vendor_names(self):
        for _id, name, _cat in generate.THIRD_PARTIES:
            self.assertRegex(name, r"^(Cloud hosting provider [AB]|Managed network provider|Payments processor|Identity provider|"
                                   r"Core banking software vendor|CDN provider|DNS provider)$")

    def test_fixtures_are_labelled(self):
        sql = (HERE / "seed-acme-postgres.sql").read_text()
        for row in re.findall(r"\('FIXTURE-[^\n]*", sql):
            self.assertIn("Test fixture, not a real", row)
            self.assertTrue(row.rstrip(");").endswith("TRUE"), row)

    def test_version_key_orders_versions(self):
        k = generate.version_key
        self.assertLess(k("1.1.1w"), k("3.0.0"))
        self.assertLess(k("3.0.13"), k("3.0.15"))
        self.assertLess(k("3.0.15"), k("3.2.2"))
        self.assertLess(k("4.1.94"), k("4.1.108"))
        self.assertGreater(k("1.1.1w"), k("1.1.1"))


class Questions(unittest.TestCase):
    def setUp(self):
        self.qs = json.loads((HERE / "demo-questions-acme.json").read_text())

    def test_shape(self):
        self.assertEqual(len(self.qs), 4)
        for q in self.qs:
            self.assertEqual(set(q), {"question", "referenceSql", "category"})
            self.assertIn("ACME", q["question"])

    def test_sql_addresses_tables_the_seed_creates(self):
        sql = (HERE / "seed-acme-postgres.sql").read_text()
        created = set(re.findall(r"CREATE TABLE ((?:acme|advisory)\.\w+)", sql))
        for q in self.qs:
            for t in re.findall(r"\b(?:FROM|JOIN)\s+([\w.]+)", q["referenceSql"]):
                if t.startswith("("):
                    continue
                self.assertTrue(t.startswith("pg."), (q["question"], t))
                self.assertIn(t[3:], created, (q["question"], t))

    def test_no_window_functions(self):
        # Server#139: window functions with PARTITION BY fail on some Postgres tables
        for q in self.qs:
            self.assertNotRegex(q["referenceSql"].upper(), r"\bOVER\s*\(")


if __name__ == "__main__":
    unittest.main()
