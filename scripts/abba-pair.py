#!/usr/bin/env python3
"""Keep the ABBA images and the app release they ship with as one named pair. See RELEASING.md.

  scripts/abba-pair.py check [--warn-if-behind] [--require-verified]
                                        the charts' image pins equal abba-pair.json, and the app pin has not moved past it.
                                        --warn-if-behind turns "the app moved past the pair" into a warning (for the "Bump pins" PR, which has to merge first);
                                        --require-verified also fails unless a verified entry covers exactly the pinned image digests (the gate before a stack release)
  scripts/abba-pair.py pin 0.10.26 [--only abba abba-agents]
                                        look up the digests of the three images tagged 0.10.26 (or of the named ones only; the rest keep their pins) (Build ABBA image runs on each
                                        app release), rewrite the pins in scripts/sync-abba-addon.py and abba-pair.json,
                                        then run scripts/sync-abba-addon.py to copy them into the four charts

`pin` needs `docker buildx` and network access to the public registry. It never marks the pair verified: the clean-room run is a person's.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAIR = ROOT / "abba-pair.json"
SYNC = ROOT / "scripts" / "sync-abba-addon.py"
REGISTRY = "us-docker.pkg.dev/thinkingsense/omnigate"
NAMES = {"abba": "ABBA_IMAGE", "abba-agents": "WORKFLOWS_IMAGE", "abba-feeds": "FEED_IMAGE"}
REF = re.compile(r"^" + re.escape(REGISTRY) + r"/(?:abba|abba-agents|abba-feeds):[0-9]+\.[0-9]+\.[0-9]+(?:-rc\.[0-9]+)?@sha256:[0-9a-f]{64}$")


def sync_pins(text):
    out = {}
    for name, const in NAMES.items():
        m = re.search(r'(?m)^' + const + r' = "([^"]+)"$', text)
        if not m:
            raise SystemExit("%s not found in scripts/sync-abba-addon.py" % const)
        out[name] = m.group(1)
    return out


def app_pin():
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "version-pins.py"), "check"], capture_output=True, text=True)
    pins = sorted({line.split()[1] for line in r.stdout.splitlines() if line.startswith("core ")})
    if len(pins) != 1:
        raise SystemExit("the core app pins disagree or are missing (scripts/version-pins.py check): %s" % pins)
    return pins[0]


def vkey(v):
    return tuple(int(x) for x in v.lstrip("v").split("-")[0].split("."))


def check(warn_if_behind=False, require_verified=False):
    pair = json.loads(PAIR.read_text())
    problems = []
    pins = sync_pins(SYNC.read_text())
    for name, ref in pair["images"].items():
        if not REF.match(ref):  # until the first pin under the ABBA names, the old registry names are accepted
            problems.append("abba-pair.json: %s is not a pinned reference: %s" % (name, ref))
        if pins.get(name) != ref:
            problems.append("%s: scripts/sync-abba-addon.py pins %s but abba-pair.json says %s" % (name, pins.get(name), ref))
    if set(pair["images"]) != set(NAMES):
        problems.append("abba-pair.json must list exactly %s" % sorted(NAMES))
    app = app_pin()
    if vkey(app) > vkey(pair["app"]):
        behind = "the app is pinned at %s but the ABBA pair was last cut for %s: run `scripts/release.sh abba %s` once the Build ABBA image run for it has finished" % (app, pair["app"], app.lstrip("v"))
        if warn_if_behind: print("::warning::" + behind)       # shown on the run, not a failure: the pins PR merges first, the ABBA pin PR after it
        else: problems.append(behind)
    if vkey(app) < vkey(pair["app"]):
        problems.append("abba-pair.json names a newer app (%s) than the pins (%s)" % (pair["app"], app))
    if require_verified:
        digests = {n: r.split("@")[-1] for n, r in pair["images"].items()}
        if not any(v.get("images") == digests for v in pair.get("verified", [])):
            problems.append("abba-pair.json: no verified entry covers exactly the pinned images. Deploy the pair, run scripts/verify-secure-deploy.sh and scripts/verify-abba.sh, then record the entry")
    if problems:
        print("\n".join(problems))
        return 1
    print("ABBA pair in step with the app: %s" % pair["app"])
    return 0


def digest(image):
    r = subprocess.run(["docker", "buildx", "imagetools", "inspect", image, "--format", "{{json .Manifest.Digest}}"], capture_output=True, text=True)
    d = r.stdout.strip().strip('"')
    if r.returncode != 0 or not re.fullmatch(r"sha256:[0-9a-f]{64}", d):
        raise SystemExit("could not read the digest of %s (is the Build ABBA image run for it finished?): %s" % (image, (r.stderr or r.stdout).strip()))
    return d


def pin(version, only=None):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-rc\.[0-9]+)?", version):
        raise SystemExit("version must look like 0.10.26 or 0.10.26-rc.1")
    only = only or list(NAMES)
    if not set(only) <= set(NAMES): raise SystemExit("--only takes names from %s" % sorted(NAMES))
    old = json.loads(PAIR.read_text())["images"]
    refs = {name: ("%s/%s:%s@%s" % (REGISTRY, name, version, digest("%s/%s:%s" % (REGISTRY, name, version)))) if name in only else old[name] for name in NAMES}
    text = SYNC.read_text()
    for name, const in NAMES.items():
        text, n = re.subn(r'(?m)^' + const + r' = "[^"]+"$', lambda _m: '%s = "%s"' % (const, refs[name]), text)
        if n != 1:
            raise SystemExit("%s not found exactly once in scripts/sync-abba-addon.py" % const)
    SYNC.write_text(text)
    PAIR.write_text(json.dumps({"_note": json.loads(PAIR.read_text())["_note"], "app": "v" + version.split("-")[0], "images": refs, "verified": []}, indent=2) + "\n")
    subprocess.run([sys.executable, str(SYNC)], check=True)
    print("pinned the pair for v%s; verified is empty until a clean-room run says otherwise" % version)
    return 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "check" and set(a[1:]) <= {"--warn-if-behind", "--require-verified"}:
        sys.exit(check("--warn-if-behind" in a, "--require-verified" in a))
    if len(a) >= 2 and a[0] == "pin" and (len(a) == 2 or a[2] == "--only" and len(a) > 3):
        sys.exit(pin(a[1], a[3:] or None))
    print(__doc__)
    sys.exit(2)
