"""python3 abba/chart/tests/test_values.py   (needs helm; skipped without it). Guards the abba values: the image keys sit in the abba block and nowhere else, are pinned by digest, and an
install with abba.enabled and NO image override renders a real image for the ABBA pod (the first AWS rehearsals always passed an override, which hid a missing default)."""
import json, os, re, shutil, subprocess, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import deploy_options as D

def render(chart, *sets):
    a = ["helm", "template", "rel", os.path.join(ROOT, chart), "--set", D.USERS] + [x for s in sets for x in ("--set", s)]
    return subprocess.run(a, capture_output=True, text=True)

@unittest.skipUnless(shutil.which("helm"), "helm is not installed")
class Values(unittest.TestCase):
    def test_images_are_in_the_abba_block_only_and_pinned(self):
        for cloud, chart in D.CHARTS.items():
            with self.subTest(chart=cloud):
                v = open(os.path.join(ROOT, chart, "values.yaml")).read(); head, _, tail = v.partition("\nabba:\n")
                self.assertNotRegex(head, r"(?m)^  image: .*omnigate/abba", "an ABBA image key leaked into another block")
                self.assertEqual(len(re.findall(r"(?m)^  image: us-docker\.pkg\.dev/thinkingsense/omnigate/abba:\S+@sha256:[0-9a-f]{64}$", tail)), 1)
                self.assertEqual(len(re.findall(r"(?m)^    image: us-docker\.pkg\.dev/thinkingsense/omnigate/abba-agents:\S+@sha256:[0-9a-f]{64}$", tail)), 1)
    def test_the_default_image_renders_without_an_override(self):
        for cloud, chart in D.CHARTS.items():
            with self.subTest(chart=cloud):
                r = render(chart, "abba.enabled=true", "demoDatasets={abba-it-risk}"); self.assertEqual(r.returncode, 0, r.stderr)
                m = re.search(r"- name: abba\n\s+image: (\S+)", r.stdout); self.assertTrue(m and m.group(1).startswith("us-docker.pkg.dev/thinkingsense/omnigate/abba:"), m and m.group(1))
                r = render(chart, "abba.enabled=true", "abba.workflows.enabled=true", "demoDatasets={abba-it-risk}", "omnigate.license=x", "omnigate.adminApiToken=t"); self.assertEqual(r.returncode, 0, r.stderr)
                imgs = set(re.findall(r"image: (\S*abba-agents\S*)", r.stdout)); self.assertEqual(len(imgs), 1, imgs)
    def test_the_feed_is_off_by_default_and_renders_when_asked(self):
        for cloud, chart in D.CHARTS.items():
            with self.subTest(chart=cloud):
                off = render(chart, "abba.enabled=true", "demoDatasets={abba-it-risk}"); self.assertEqual(off.returncode, 0, off.stderr); self.assertNotIn("abba-feeds", off.stdout)
                on = render(chart, "abba.enabled=true", "abba.feed.enabled=true", "demoDatasets={abba-it-risk}"); self.assertEqual(on.returncode, 0, on.stderr)
                imgs = set(re.findall(r"image: (\S*abba-feeds\S*)", on.stdout)); self.assertEqual(len(imgs), 1, imgs)
                self.assertRegex(next(iter(imgs)), r"@sha256:[0-9a-f]{64}$"); self.assertIn("feed_writer", on.stdout); self.assertIn("FEED_INTERVAL_MINUTES", on.stdout)
    def test_the_feed_refuses_to_install_without_what_it_needs(self):
        chart = D.CHARTS["aws"]
        self.assertNotEqual(render(chart, "abba.feed.enabled=true").returncode, 0)
        r = render(chart, "abba.enabled=true", "abba.feed.enabled=true", "demoDataset=treasury"); self.assertNotEqual(r.returncode, 0); self.assertIn("abba-it-risk", r.stderr)
    def test_the_workflow_pods_read_with_a_sql_reader_token_never_the_admin_one(self):
        """Server#313: the workflow pods only read through POST /api/query, so they hold a derived sql_reader token, which the app registers beside the admin one."""
        def docs(r):   # Secrets only, by name: {name: {"stringData": {key: value}}} (no PyYAML here; helm quotes every stringData value)
            out = {}
            for doc in r.stdout.split("\n---\n"):
                kind = re.search(r"(?m)^kind: (\S+)", doc); name = re.search(r"(?m)^  name: (\S+)", doc)
                if kind and name and kind.group(1) == "Secret":
                    out[("Secret", name.group(1))] = {"stringData": {k: json.loads(v) for k, v in re.findall(r'(?m)^  ([A-Z_]+): ("(?:[^"\\]|\\.)*")', doc)}}
            return out
        for cloud, chart in D.CHARTS.items():
            for name, sets in (("abba", ["abba.enabled=true", "abba.workflows.enabled=true", "demoDatasets={abba-it-risk}", "omnigate.license=x"]),
                               ("payment", ["paymentWorkflow.enabled=true", "demoDataset=treasury"])):
                with self.subTest(chart=cloud, addon=name):
                    r = render(chart, *sets, "omnigate.adminApiToken=admin-313"); self.assertEqual(r.returncode, 0, r.stderr)
                    d = docs(r)
                    tokens = [v["stringData"]["OMNIGATE_AUTH_API_TOKENS"] for (k, _), v in d.items() if k == "Secret" and "OMNIGATE_AUTH_API_TOKENS" in v.get("stringData", {})]
                    self.assertEqual(len(tokens), 1, tokens)
                    admin, reader = tokens[0].split(",")
                    self.assertEqual(admin, "admin-313:admin"); self.assertRegex(reader, r"^[0-9a-f]{64}:sql_reader$")
                    pod = [v["stringData"] for (k, n), v in d.items() if k == "Secret" and n.endswith("-abba-agents" if name == "abba" else "-payment-workflow")]
                    self.assertEqual(len(pod), 1, [n for k, n in d if k == "Secret"])
                    self.assertEqual(pod[0]["ASK_QUERY_TOKEN"], reader.split(":")[0])
                    self.assertNotIn("admin-313", "".join(str(v) for v in pod[0].values()), "the admin token reached a workflow pod")
                    pinned = render(chart, *sets, "omnigate.adminApiToken=admin-313", "omnigate.sqlReaderApiToken=reader-313"); self.assertEqual(pinned.returncode, 0, pinned.stderr)
                    self.assertIn("admin-313:admin,reader-313:sql_reader", pinned.stdout)
if __name__ == "__main__": unittest.main()
