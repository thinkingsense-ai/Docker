#!/usr/bin/env python3
"""ACME estate model for the Daily Threat Advisory: generate the Postgres seed.

ACME is a FICTIONAL financial services firm. No real bank, vendor or person is named in its estate:
third parties are named by category, people only by role. Software components are real open-source
package names, because public vulnerability data refers to them (that is what keeps exposure matching honest);
their versions here are invented.

The 1,240 business services are an exact port of the website's estate generator
(ThinkingSenseWebPages content/estate.ts, seed 20261204), so the advisory and the /estate-wide page show the same firm:
same ids, names, business lines, important flags, failing controls, open findings, vendor changes and customer counts.
Everything the website does not model (applications, components, platforms, third parties, control-test history,
failover tests, roles) comes from a SECOND random stream with its own seed, so changing it never moves the website's numbers.

Dates are written relative to the day the seed is loaded (CURRENT_DATE - n), so the answers are the same whichever day it is
loaded; a running showcase re-anchors by reloading.

Usage: python3 generate.py [--out seed-acme-postgres.sql]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

MODEL_VERSION = "1.0"
WEBSITE_SEED = 20261204
EXTENSION_SEED = 20261205

# ---- Website model (content/estate.ts): keep byte-for-byte equivalent -------------------------------------------------
CONTROLS = [
    "Privileged access review",
    "Patch within policy window",
    "Backup restore test",
    "Change approval",
    "Logging to security monitoring",
    "Encryption key rotation",
]
VENDORS = [
    "Managed network provider",
    "Cloud hosting provider",
    "Payments processor",
    "Identity provider",
    "Core banking software vendor",
]
LINES = ["Payments", "Cards", "Retail banking", "Markets", "Wealth", "Treasury", "Corporate banking"]
FUNCTIONS = {
    "Payments": ["Faster payments gateway", "Wire transfer hub", "Payment screening", "Direct debit engine", "SWIFT messaging", "Payment reconciliation"],
    "Cards": ["Card authorisation", "Card fraud scoring", "Chargeback handling", "Card issuing", "Tokenisation service"],
    "Retail banking": ["Mobile banking app", "Online banking", "Customer onboarding", "Account opening", "Branch teller platform", "Mortgage origination"],
    "Markets": ["Trade capture", "Market data feed", "Risk engine", "Trade confirmation", "Collateral management"],
    "Wealth": ["Portfolio management", "Client reporting", "Advisor workstation", "Fund dealing"],
    "Treasury": ["Liquidity management", "Cash forecasting", "FX dealing", "Intraday liquidity monitor"],
    "Corporate banking": ["Trade finance", "Corporate payments portal", "Cash pooling", "Loan servicing", "Host-to-host connectivity"],
}
REGIONS = ["UK", "EU", "US", "APAC", "LatAm", "Middle East", "Canada", "India"]
TIERS = ["primary", "standby", "batch", "API", "reporting", "partner"]
TOTAL_SERVICES = 1240
CONTROLS_TESTED = 18600
SYSTEMS = 14


def mulberry32(seed: int):
    """The website's rng(): mulberry32 with JavaScript's 32-bit integer semantics."""
    state = [seed & 0xFFFFFFFF]

    def imul(a: int, b: int) -> int:
        return (a * b) & 0xFFFFFFFF

    def nxt() -> float:
        a = (state[0] + 0x6D2B79F5) & 0xFFFFFFFF
        state[0] = a
        t = imul(a ^ (a >> 15), 1 | a)
        t = ((t + imul(t ^ (t >> 7), 61 | t)) & 0xFFFFFFFF) ^ t
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296

    return nxt


def js_round(x: float) -> int:
    return math.floor(x + 0.5)


def website_services() -> list[dict]:
    r = mulberry32(WEBSITE_SEED)

    def pick(xs):
        return xs[math.floor(r() * len(xs))]

    out: list[dict] = []
    seen: set[str] = set()
    while len(out) < TOTAL_SERVICES:
        line = pick(LINES)
        function, region, tier = pick(FUNCTIONS[line]), pick(REGIONS), pick(TIERS)
        name = f"{function} ({region}, {tier})"
        if name in seen:
            continue
        seen.add(name)
        important = r() < 0.22
        control_failing = (CONTROLS[0] if r() < 0.45 else pick(CONTROLS)) if r() < 0.2 else None
        vuln = None
        if r() < (0.34 if important else 0.18):
            severity = 7 + js_round(r() * 30) / 10
            vuln = {"severity": severity, "days": 3 + math.floor(r() * 60)}
        vendor_change = (VENDORS[0] if r() < 0.55 else pick(VENDORS)) if r() < 0.3 else None
        customers = js_round((200 + r() * 4800) if important else (5 + r() * 600)) * 1000
        out.append({
            "id": f"SVC-{len(out) + 1:04d}", "name": name, "line": line, "important": important,
            "controlFailing": control_failing, "vuln": vuln, "vendorChange": vendor_change, "customers": customers,
            # not in the website's object, but in its name: kept so the extension does not have to parse it
            "_function": function, "_region": region, "_tier": tier,
        })
    return out


def website_fingerprint(services: list[dict]) -> str:
    """sha256 of the services exactly as the website's JSON.stringify(estate) writes them."""
    keys = ["id", "name", "line", "important", "controlFailing", "vuln", "vendorChange", "customers"]

    def num(v):
        return json.dumps(v) if not isinstance(v, float) or not v.is_integer() else str(int(v))

    def obj(s):
        parts = []
        for k in keys:
            v = s[k]
            if isinstance(v, dict):
                v = "{" + ",".join(f'"{kk}":{num(vv)}' for kk, vv in v.items()) + "}"
            elif isinstance(v, bool) or v is None:
                v = json.dumps(v)
            elif isinstance(v, (int, float)):
                v = num(v)
            else:
                v = json.dumps(v, ensure_ascii=False)
            parts.append(f'"{k}":{v}')
        return "{" + ",".join(parts) + "}"

    return hashlib.sha256(("[" + ",".join(obj(s) for s in services) + "]").encode()).hexdigest()


# ---- ACME extension (not on the website) -----------------------------------------------------------------------------
THIRD_PARTIES = [
    # id, name, category
    ("TP-01", "Cloud hosting provider A", "cloud hosting"),
    ("TP-02", "Cloud hosting provider B", "cloud hosting"),
    ("TP-03", "Managed network provider", "managed network"),
    ("TP-04", "Payments processor", "payments processor"),
    ("TP-05", "Identity provider", "identity provider"),
    ("TP-06", "Core banking software vendor", "core banking vendor"),
    ("TP-07", "CDN provider", "CDN"),
    ("TP-08", "DNS provider", "DNS"),
]
# the website's vendor names map onto these ids; its single "Cloud hosting provider" is ACME's provider A
WEBSITE_VENDOR_TP = {
    "Managed network provider": "TP-03", "Cloud hosting provider": "TP-01", "Payments processor": "TP-04",
    "Identity provider": "TP-05", "Core banking software vendor": "TP-06",
}
# vendor-to-vendor dependencies (the "through another vendor" path), with the region the dependency sits in
THIRD_PARTY_DEPENDENCIES = [
    ("TP-04", "TP-02", "US"), ("TP-04", "TP-02", "EU"),
    ("TP-05", "TP-01", "US"), ("TP-05", "TP-01", "EU"),
    ("TP-06", "TP-01", "UK"),
    ("TP-07", "TP-08", "US"),
]
PLATFORMS = [
    # id, name, kind, operator third party (null = ACME's own)
    ("PL-01", "Public cloud A", "public cloud", "TP-01"),
    ("PL-02", "Public cloud B", "public cloud", "TP-02"),
    ("PL-03", "Data centre 1 (UK)", "owned data centre", None),
    ("PL-04", "Data centre 2 (US)", "owned data centre", None),
    ("PL-05", "Mainframe core (UK)", "mainframe", None),
]
SOURCE_SYSTEMS = [
    "Identity governance", "Vulnerability scanner", "Patch management", "Backup console", "Change management",
    "Security monitoring", "Key management", "Cloud posture A", "Cloud posture B", "Mainframe security",
    "Privileged access vault", "Endpoint management", "Network configuration", "GRC control testing",
]
# which source systems record each control's tests (a control is tested where its evidence lives)
CONTROL_SOURCES = {
    "Privileged access review": ["Identity governance", "Privileged access vault", "Mainframe security"],
    "Patch within policy window": ["Patch management", "Vulnerability scanner", "Endpoint management"],
    "Backup restore test": ["Backup console", "GRC control testing"],
    "Change approval": ["Change management", "Network configuration"],
    "Logging to security monitoring": ["Security monitoring", "Cloud posture A", "Cloud posture B"],
    "Encryption key rotation": ["Key management", "GRC control testing"],
}
CONTROL_WINDOW_DAYS = {  # how often each control is tested, days
    "Privileged access review": 90, "Patch within policy window": 30, "Backup restore test": 90,
    "Change approval": 30, "Logging to security monitoring": 30, "Encryption key rotation": 180,
}
OWNER_ROLES = {
    "Payments": "Head of Payments Operations", "Cards": "Head of Cards Operations",
    "Retail banking": "Head of Retail Banking Technology", "Markets": "Head of Markets Technology",
    "Wealth": "Head of Wealth Platforms", "Treasury": "Head of Treasury Operations",
    "Corporate banking": "Head of Corporate Banking Technology",
}
OTHER_ROLES = ["Chief Information Security Officer", "Chief Risk Officer", "Head of Technology and Operational Risk",
               "Head of Third-Party Risk", "Head of Resilience", "Duty Security Analyst"]

# Real open-source packages; versions are invented but shaped like the real ones. version_key orders them numerically.
COMPONENTS = [
    # package, ecosystem, versions
    ("openssl", "generic", ["1.1.1w", "3.0.13", "3.0.15", "3.2.2", "3.4.0"]),
    ("zlib", "generic", ["1.2.13", "1.3.0", "1.3.1"]),
    ("libxml2", "generic", ["2.10.4", "2.11.7", "2.12.6", "2.13.4"]),
    ("curl", "generic", ["7.88.1", "8.5.0", "8.9.1", "8.11.0"]),
    ("openssh", "generic", ["8.9.1", "9.6.0", "9.8.1"]),
    ("nginx", "generic", ["1.24.0", "1.26.2", "1.27.3"]),
    ("log4j-core", "maven", ["2.17.2", "2.20.0", "2.23.1", "2.24.1"]),
    ("spring-core", "maven", ["5.3.31", "6.0.19", "6.1.14"]),
    ("jackson-databind", "maven", ["2.13.5", "2.15.4", "2.17.2"]),
    ("netty-codec-http", "maven", ["4.1.94", "4.1.108", "4.1.115"]),
    ("tomcat-embed-core", "maven", ["9.0.85", "10.1.24", "10.1.33"]),
    ("bcprov-jdk18on", "maven", ["1.76.0", "1.78.1", "1.79.0"]),
    ("kafka-clients", "maven", ["3.4.1", "3.6.2", "3.8.1"]),
    ("postgresql-jdbc", "maven", ["42.5.4", "42.7.3", "42.7.4"]),
    ("express", "npm", ["4.18.2", "4.19.2", "4.21.1"]),
    ("lodash", "npm", ["4.17.20", "4.17.21"]),
    ("axios", "npm", ["1.6.8", "1.7.4", "1.7.9"]),
    ("react", "npm", ["17.0.2", "18.2.0", "18.3.1"]),
    ("django", "pypi", ["4.2.11", "4.2.16", "5.0.9", "5.1.3"]),
    ("requests", "pypi", ["2.31.0", "2.32.3"]),
    ("cryptography", "pypi", ["41.0.7", "42.0.8", "43.0.3"]),
    ("golang-stdlib", "go", ["1.21.13", "1.22.9", "1.23.3"]),
    ("redis", "generic", ["6.2.14", "7.2.5", "7.4.1"]),
    ("glibc", "generic", ["2.35.0", "2.38.0", "2.39.0"]),
]
# component sets by kind of application (what a real app of that kind would carry)
STACKS = {
    "java": ["openssl", "zlib", "log4j-core", "spring-core", "jackson-databind", "netty-codec-http", "tomcat-embed-core",
             "bcprov-jdk18on", "kafka-clients", "postgresql-jdbc", "glibc", "curl"],
    "web": ["openssl", "zlib", "nginx", "express", "lodash", "axios", "react", "curl", "glibc", "openssh"],
    "python": ["openssl", "zlib", "libxml2", "django", "requests", "cryptography", "redis", "glibc", "curl", "openssh"],
    "go": ["openssl", "zlib", "golang-stdlib", "redis", "glibc", "curl", "openssh"],
    "mainframe": ["openssl", "zlib", "libxml2", "openssh"],
}
INTERNET_FACING_FUNCTIONS = {
    "Faster payments gateway", "Mobile banking app", "Online banking", "Customer onboarding", "Account opening",
    "Corporate payments portal", "Card authorisation", "Tokenisation service", "Host-to-host connectivity", "Fund dealing",
    "Client reporting", "Market data feed",
}


def version_key(v: str) -> int:
    parts = [int("".join(ch for ch in p if ch.isdigit()) or 0) for p in v.split(".")][:3]
    while len(parts) < 3:
        parts.append(0)
    # 1.1.1w: a trailing letter is a later patch
    letter = ord(v[-1]) - ord("a") + 1 if v[-1].isalpha() else 0
    return parts[0] * 1_000_000_000 + parts[1] * 1_000_000 + parts[2] * 1_000 + letter


def build() -> dict:
    services = website_services()
    r = mulberry32(EXTENSION_SEED)

    def pick(xs):
        return xs[math.floor(r() * len(xs))]

    # applications: one per (function, region); services of different tiers share it
    apps: dict[tuple[str, str], dict] = {}
    for s in services:
        key = (s["_function"], s["_region"])
        if key in apps:
            continue
        line = s["line"]
        if line in ("Payments", "Cards", "Retail banking") and s["_function"] not in INTERNET_FACING_FUNCTIONS and r() < 0.45:
            platform = "PL-05"
            stack = "mainframe"
        else:
            roll = r()
            platform = "PL-01" if roll < 0.40 else "PL-02" if roll < 0.65 else ("PL-03" if s["_region"] in ("UK", "EU", "Middle East", "India") else "PL-04")
            stack = "web" if s["_function"] in INTERNET_FACING_FUNCTIONS and r() < 0.6 else pick(["java", "java", "python", "go"])
        apps[key] = {
            "app_id": f"APP-{len(apps) + 1:03d}", "name": f"{s['_function']} ({s['_region']})", "function": s["_function"],
            "business_line": line, "region": s["_region"], "platform_id": platform, "stack": stack,
            "internet_facing": s["_function"] in INTERNET_FACING_FUNCTIONS,
        }

    comp_ids = {pkg: f"CMP-{i + 1:02d}" for i, (pkg, _, _) in enumerate(COMPONENTS)}
    versions = {pkg: vs for pkg, _, vs in COMPONENTS}
    app_components = []
    for app in apps.values():
        pkgs = STACKS[app["stack"]]
        chosen = [p for p in pkgs if p in ("openssl", "zlib", "glibc") or r() < 0.7]
        for p in chosen:
            vs = versions[p]
            # older versions are more likely on the mainframe and in owned data centres (slower patching)
            bias = 0.55 if app["platform_id"] in ("PL-03", "PL-04", "PL-05") else 0.3
            v = vs[0] if r() < bias * 0.5 else pick(vs)
            app_components.append({"app_id": app["app_id"], "component_id": comp_ids[p], "version": v})

    # services: website columns plus the extension
    svc_rows = []
    svc_apps = []
    svc_tps: list[tuple[str, str, str, str]] = []
    for s in services:
        app = apps[(s["_function"], s["_region"])]
        tolerance = pick([2, 4, 8, 24]) if s["important"] else None
        svc_rows.append({**s, "app": app, "tolerance": tolerance, "owner": OWNER_ROLES[s["line"]]})
        svc_apps.append((s["id"], app["app_id"], "runs on"))
        # a shared reporting app for reporting-tier services
        # third parties: hosting from the platform, then by kind of service
        plat = next(p for p in PLATFORMS if p[0] == app["platform_id"])
        if plat[3]:
            svc_tps.append((s["id"], plat[3], s["_region"], "hosting"))
        if s["line"] in ("Payments", "Cards") or s["_function"] in ("Corporate payments portal", "Host-to-host connectivity"):
            svc_tps.append((s["id"], "TP-04", s["_region"], "payments processing"))
        if app["internet_facing"]:
            svc_tps.append((s["id"], "TP-07", s["_region"], "content delivery"))
            svc_tps.append((s["id"], "TP-08", s["_region"], "name resolution"))
        if app["internet_facing"] or r() < 0.5:
            svc_tps.append((s["id"], "TP-05", s["_region"], "sign-in"))
        if s["line"] in ("Retail banking", "Corporate banking") or app["platform_id"] == "PL-05":
            svc_tps.append((s["id"], "TP-06", s["_region"], "core banking"))
        if app["platform_id"] in ("PL-03", "PL-04", "PL-05"):
            svc_tps.append((s["id"], "TP-03", s["_region"], "network"))
        # a website vendor change implies the service uses that vendor
        if s["vendorChange"]:
            tp = WEBSITE_VENDOR_TP[s["vendorChange"]]
            if not any(x[0] == s["id"] and x[1] == tp for x in svc_tps):
                svc_tps.append((s["id"], tp, s["_region"], "vendor change"))

    # control tests: exactly 18,600 across the 14 source systems. Two or three tests per (service, control);
    # the latest result agrees with the website's failing control; earlier ones carry a patch-gap history.
    pairs = [(s, c) for s in services for c in CONTROLS]  # 7,440
    extra_needed = CONTROLS_TESTED - 2 * len(pairs)  # 3,720
    order = list(range(len(pairs)))
    for i in range(len(order) - 1, 0, -1):  # Fisher-Yates on the extension stream
        j = math.floor(r() * (i + 1))
        order[i], order[j] = order[j], order[i]
    three = set(order[:extra_needed])
    tests = []
    for idx, (s, c) in enumerate(pairs):
        n = 3 if idx in three else 2
        window = CONTROL_WINDOW_DAYS[c]
        latest_ago = math.floor(r() * window)
        src = pick(CONTROL_SOURCES[c])
        for k in range(n):
            days_ago = latest_ago + k * window + (math.floor(r() * 7) if k else 0)
            if k == 0:
                result = "fail" if s["controlFailing"] == c else "pass"
            else:
                p = 0.08
                if c == "Patch within policy window":
                    p = 0.45 if (s["important"] and s["vuln"]) else 0.15 if s["vuln"] else 0.06
                result = "fail" if r() < p else "pass"
            tests.append((s["id"], c, src, days_ago, result))
    assert len(tests) == CONTROLS_TESTED, len(tests)

    # failover tests for services that have a standby or primary role
    failovers = []
    for s in services:
        if s["_tier"] in ("primary", "standby", "API") or s["important"]:
            ago = 10 + math.floor(r() * 390)
            result = "fail" if r() < 0.07 else "pass"
            failovers.append((s["id"], ago, result))

    return {"services": svc_rows, "apps": list(apps.values()), "app_components": app_components, "svc_apps": svc_apps,
            "svc_tps": svc_tps, "tests": tests, "failovers": failovers, "comp_ids": comp_ids,
            "fingerprint": website_fingerprint(services)}


def q(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        return str(v)
    return "'" + str(v).replace("'", "''") + "'"


def rows_sql(table: str, cols: list[str], rows: list[tuple], chunk: int = 500) -> str:
    out = []
    for i in range(0, len(rows), chunk):
        body = ",\n".join("(" + ", ".join(v if isinstance(v, _Raw) else q(v) for v in row) + ")" for row in rows[i:i + chunk])
        out.append(f"INSERT INTO {table} ({', '.join(cols)}) VALUES\n{body};")
    return "\n".join(out)


class _Raw(str):
    """A value written into the SQL as is (a date expression)."""


def ago(n: int) -> _Raw:
    return _Raw(f"CURRENT_DATE - {int(n)}")


SCHEMA = """
CREATE SCHEMA IF NOT EXISTS acme;
DROP TABLE IF EXISTS acme.model_info, acme.roles, acme.third_parties, acme.third_party_dependencies, acme.platforms, acme.applications,
  acme.components, acme.application_components, acme.services, acme.service_applications, acme.service_third_parties,
  acme.source_systems, acme.controls, acme.control_tests, acme.failover_tests, acme.vulnerability_findings, acme.vendor_changes CASCADE;

CREATE TABLE acme.model_info (
  model_version VARCHAR(10) PRIMARY KEY, website_seed INT NOT NULL, extension_seed INT NOT NULL,
  website_fingerprint CHAR(64) NOT NULL, loaded_on DATE NOT NULL DEFAULT CURRENT_DATE, note VARCHAR(400) NOT NULL);
COMMENT ON TABLE acme.model_info IS 'ACME is a FICTIONAL financial services firm used by the Thinking Sense Daily Threat Advisory. One row: the model version every post states, the seeds it was generated from, and the day it was loaded (all dates are relative to that day).';

CREATE TABLE acme.roles (role_id VARCHAR(10) PRIMARY KEY, title VARCHAR(80) NOT NULL);
COMMENT ON TABLE acme.roles IS 'Roles at the fictional firm ACME. People appear only as roles, never names.';

CREATE TABLE acme.third_parties (third_party_id VARCHAR(10) PRIMARY KEY, name VARCHAR(60) NOT NULL, category VARCHAR(40) NOT NULL);
COMMENT ON TABLE acme.third_parties IS 'Third parties ACME depends on, named only by category (never a real vendor). category is what an outage or advisory is mapped to.';

CREATE TABLE acme.third_party_dependencies (third_party_id VARCHAR(10) NOT NULL REFERENCES acme.third_parties, depends_on_id VARCHAR(10) NOT NULL REFERENCES acme.third_parties,
  region VARCHAR(20) NOT NULL, PRIMARY KEY (third_party_id, depends_on_id, region));
COMMENT ON TABLE acme.third_party_dependencies IS 'A third party that itself runs on another third party in a region: the path by which an outage reaches ACME through another vendor.';

CREATE TABLE acme.platforms (platform_id VARCHAR(10) PRIMARY KEY, name VARCHAR(60) NOT NULL, kind VARCHAR(30) NOT NULL,
  operated_by VARCHAR(10) REFERENCES acme.third_parties);
COMMENT ON TABLE acme.platforms IS 'Where ACME applications run: two public clouds (operated by third parties), two owned data centres and a mainframe core. operated_by is null for ACME''s own.';

CREATE TABLE acme.applications (app_id VARCHAR(10) PRIMARY KEY, name VARCHAR(80) NOT NULL, business_line VARCHAR(30) NOT NULL,
  region VARCHAR(20) NOT NULL, platform_id VARCHAR(10) NOT NULL REFERENCES acme.platforms, stack VARCHAR(20) NOT NULL, internet_facing BOOLEAN NOT NULL);
COMMENT ON TABLE acme.applications IS 'ACME applications, one per business function and region; several business services (tiers) share one. internet_facing: reachable from the internet.';

CREATE TABLE acme.components (component_id VARCHAR(10) PRIMARY KEY, package VARCHAR(40) NOT NULL UNIQUE, ecosystem VARCHAR(20) NOT NULL);
COMMENT ON TABLE acme.components IS 'Software components in ACME''s bill of materials. package is the real open-source package name public vulnerability data uses; ecosystem is maven, npm, pypi, go or generic.';

CREATE TABLE acme.application_components (app_id VARCHAR(10) NOT NULL REFERENCES acme.applications, component_id VARCHAR(10) NOT NULL REFERENCES acme.components,
  version VARCHAR(20) NOT NULL, version_key BIGINT NOT NULL, PRIMARY KEY (app_id, component_id));
COMMENT ON TABLE acme.application_components IS 'Software bill of materials: which version of each component an application runs. version_key orders versions numerically (compare it, not the text). Versions are invented.';

CREATE TABLE acme.services (service_id VARCHAR(10) PRIMARY KEY, name VARCHAR(80) NOT NULL, business_line VARCHAR(30) NOT NULL,
  business_function VARCHAR(60) NOT NULL, region VARCHAR(20) NOT NULL, tier VARCHAR(20) NOT NULL, important BOOLEAN NOT NULL,
  customers INT NOT NULL, impact_tolerance_hours INT, owner_role VARCHAR(10) NOT NULL REFERENCES acme.roles);
COMMENT ON TABLE acme.services IS 'ACME business services (1,240; the same firm as the website''s estate-wide page). important = an important business service in the operational-resilience sense; impact_tolerance_hours = the longest disruption it may suffer (important services only).';

CREATE TABLE acme.service_applications (service_id VARCHAR(10) NOT NULL REFERENCES acme.services, app_id VARCHAR(10) NOT NULL REFERENCES acme.applications,
  relation VARCHAR(20) NOT NULL, PRIMARY KEY (service_id, app_id));
COMMENT ON TABLE acme.service_applications IS 'Which applications each business service runs on.';

CREATE TABLE acme.service_third_parties (service_id VARCHAR(10) NOT NULL REFERENCES acme.services, third_party_id VARCHAR(10) NOT NULL REFERENCES acme.third_parties,
  region VARCHAR(20) NOT NULL, purpose VARCHAR(30) NOT NULL, PRIMARY KEY (service_id, third_party_id, region));
COMMENT ON TABLE acme.service_third_parties IS 'Direct dependencies of a business service on a third party, in a region. Indirect ones go through acme.third_party_dependencies.';

CREATE TABLE acme.source_systems (system_id VARCHAR(10) PRIMARY KEY, name VARCHAR(40) NOT NULL);
COMMENT ON TABLE acme.source_systems IS 'The 14 systems ACME''s control test results come from.';

CREATE TABLE acme.controls (control_id VARCHAR(10) PRIMARY KEY, name VARCHAR(60) NOT NULL, test_every_days INT NOT NULL);
COMMENT ON TABLE acme.controls IS 'Key controls tested on every business service, and how often each is tested.';

CREATE TABLE acme.control_tests (test_id INT PRIMARY KEY, service_id VARCHAR(10) NOT NULL REFERENCES acme.services, control_id VARCHAR(10) NOT NULL REFERENCES acme.controls,
  system_id VARCHAR(10) NOT NULL REFERENCES acme.source_systems, tested_on DATE NOT NULL, result VARCHAR(4) NOT NULL CHECK (result IN ('pass','fail')));
COMMENT ON TABLE acme.control_tests IS 'Control test results (18,600 across 14 source systems): every test of every key control on every business service, latest and earlier. A fail on control CTL-2 (Patch within policy window) is a missed patch window.';

CREATE TABLE acme.failover_tests (service_id VARCHAR(10) NOT NULL REFERENCES acme.services, tested_on DATE NOT NULL, result VARCHAR(4) NOT NULL CHECK (result IN ('pass','fail')),
  PRIMARY KEY (service_id, tested_on));
COMMENT ON TABLE acme.failover_tests IS 'Failover (recovery) tests of a business service. A service with no row has never been failover-tested.';

CREATE TABLE acme.vulnerability_findings (finding_id INT PRIMARY KEY, service_id VARCHAR(10) NOT NULL REFERENCES acme.services, severity NUMERIC(3,1) NOT NULL,
  opened_on DATE NOT NULL, internet_facing BOOLEAN NOT NULL);
COMMENT ON TABLE acme.vulnerability_findings IS 'Open vulnerability findings from ACME''s own scanner (the website''s exploitable findings). severity is CVSS-like, 7.0 to 10.0.';

CREATE TABLE acme.vendor_changes (change_id INT PRIMARY KEY, service_id VARCHAR(10) NOT NULL REFERENCES acme.services, third_party_id VARCHAR(10) NOT NULL REFERENCES acme.third_parties,
  changed_on DATE NOT NULL, reviewed BOOLEAN NOT NULL);
COMMENT ON TABLE acme.vendor_changes IS 'Changes a third party made in ACME''s estate in the last 30 days, and whether anyone at ACME reviewed them.';
"""

ADVISORY = """
-- Feed-side tables. Filled by the feed pipeline from slice 0b on; until then they hold TEST FIXTURES only (is_fixture = true),
-- clearly not real advisories, so the standing questions can be exercised. A fixture never appears in a published post.
CREATE SCHEMA IF NOT EXISTS advisory;
DROP TABLE IF EXISTS advisory.flaws, advisory.outages CASCADE;
CREATE TABLE advisory.flaws (flaw_id VARCHAR(40) PRIMARY KEY, title VARCHAR(200) NOT NULL, package VARCHAR(40) NOT NULL,
  introduced_version VARCHAR(20) NOT NULL, introduced_version_key BIGINT NOT NULL, fixed_version VARCHAR(20) NOT NULL, fixed_version_key BIGINT NOT NULL, severity NUMERIC(3,1) NOT NULL, exploited BOOLEAN NOT NULL,
  status VARCHAR(10) NOT NULL CHECK (status IN ('open','closed')), source_url VARCHAR(400), is_fixture BOOLEAN NOT NULL);
COMMENT ON TABLE advisory.flaws IS 'Software flaws from public feeds, mapped to a component package: a version is affected when introduced_version_key <= version_key < fixed_version_key (one row per affected release line). exploited = listed as exploited in the wild. is_fixture = a made-up test row, never published.';
CREATE TABLE advisory.outages (outage_id VARCHAR(40) PRIMARY KEY, title VARCHAR(200) NOT NULL, third_party_id VARCHAR(10) NOT NULL,
  region VARCHAR(20) NOT NULL, status VARCHAR(10) NOT NULL CHECK (status IN ('open','resolved')), started_at TIMESTAMP NOT NULL,
  source_url VARCHAR(400), is_fixture BOOLEAN NOT NULL);
COMMENT ON TABLE advisory.outages IS 'Third-party outages from public status pages, mapped to the ACME third party (by category) and region they hit. is_fixture = a made-up test row, never published.';
INSERT INTO advisory.flaws VALUES
 ('FIXTURE-FLAW-1', 'Test fixture, not a real advisory: exploited flaw in a TLS library', 'openssl', '3.0.0', 3000000000, '3.0.15', 3000015000, 9.1, TRUE, 'open', NULL, TRUE);
INSERT INTO advisory.outages VALUES
 ('FIXTURE-OUTAGE-1', 'Test fixture, not a real outage: regional outage at a cloud hosting provider', 'TP-02', 'US', 'open', CURRENT_TIMESTAMP - INTERVAL '3' HOUR, NULL, TRUE);
"""


def render(m: dict) -> str:
    parts = [
        "-- GENERATED by demos/acme-estate/generate.py: do not edit by hand. ACME is a FICTIONAL firm (see README.md).",
        "-- Reload by running this file again; dates are relative to the day it is loaded.",
        SCHEMA,
        rows_sql("acme.model_info", ["model_version", "website_seed", "extension_seed", "website_fingerprint", "note"],
                 [(MODEL_VERSION, WEBSITE_SEED, EXTENSION_SEED, m["fingerprint"],
                   "ACME is fictional. Services match the website estate-wide page; everything else is invented. Component versions are invented.")]),
    ]
    roles = sorted(set(OWNER_ROLES.values())) + OTHER_ROLES
    role_ids = {t: f"ROLE-{i + 1:02d}" for i, t in enumerate(roles)}
    parts.append(rows_sql("acme.roles", ["role_id", "title"], [(role_ids[t], t) for t in roles]))
    parts.append(rows_sql("acme.third_parties", ["third_party_id", "name", "category"], THIRD_PARTIES))
    parts.append(rows_sql("acme.third_party_dependencies", ["third_party_id", "depends_on_id", "region"], THIRD_PARTY_DEPENDENCIES))
    parts.append(rows_sql("acme.platforms", ["platform_id", "name", "kind", "operated_by"], PLATFORMS))
    parts.append(rows_sql("acme.applications", ["app_id", "name", "business_line", "region", "platform_id", "stack", "internet_facing"],
                          [(a["app_id"], a["name"], a["business_line"], a["region"], a["platform_id"], a["stack"], a["internet_facing"]) for a in m["apps"]]))
    parts.append(rows_sql("acme.components", ["component_id", "package", "ecosystem"],
                          [(m["comp_ids"][p], p, e) for p, e, _ in COMPONENTS]))
    parts.append(rows_sql("acme.application_components", ["app_id", "component_id", "version", "version_key"],
                          [(c["app_id"], c["component_id"], c["version"], version_key(c["version"])) for c in m["app_components"]]))
    parts.append(rows_sql("acme.services", ["service_id", "name", "business_line", "business_function", "region", "tier", "important", "customers",
                                            "impact_tolerance_hours", "owner_role"],
                          [(s["id"], s["name"], s["line"], s["_function"], s["_region"], s["_tier"], s["important"], s["customers"],
                            s["tolerance"], role_ids[s["owner"]]) for s in m["services"]]))
    parts.append(rows_sql("acme.service_applications", ["service_id", "app_id", "relation"], m["svc_apps"]))
    seen = set()
    stp = []
    for row in m["svc_tps"]:
        if row[:3] not in seen:
            seen.add(row[:3])
            stp.append(row)
    parts.append(rows_sql("acme.service_third_parties", ["service_id", "third_party_id", "region", "purpose"], stp))
    sys_ids = {n: f"SYS-{i + 1:02d}" for i, n in enumerate(SOURCE_SYSTEMS)}
    ctl_ids = {n: f"CTL-{i + 1}" for i, n in enumerate(CONTROLS)}
    parts.append(rows_sql("acme.source_systems", ["system_id", "name"], [(sys_ids[n], n) for n in SOURCE_SYSTEMS]))
    parts.append(rows_sql("acme.controls", ["control_id", "name", "test_every_days"], [(ctl_ids[c], c, CONTROL_WINDOW_DAYS[c]) for c in CONTROLS]))
    parts.append(rows_sql("acme.control_tests", ["test_id", "service_id", "control_id", "system_id", "tested_on", "result"],
                          [(i + 1, s, ctl_ids[c], sys_ids[src], ago(d), res) for i, (s, c, src, d, res) in enumerate(m["tests"])], chunk=1000))
    parts.append(rows_sql("acme.failover_tests", ["service_id", "tested_on", "result"], [(s, ago(d), res) for s, d, res in m["failovers"]]))
    findings = [(i + 1, s["id"], s["vuln"]["severity"], ago(s["vuln"]["days"]), True)
                for i, s in enumerate(x for x in m["services"] if x["vuln"])]
    parts.append(rows_sql("acme.vulnerability_findings", ["finding_id", "service_id", "severity", "opened_on", "internet_facing"], findings))
    r = mulberry32(EXTENSION_SEED + 1)
    changes = [(i + 1, s["id"], WEBSITE_VENDOR_TP[s["vendorChange"]], ago(math.floor(r() * 30)), False)
               for i, s in enumerate(x for x in m["services"] if x["vendorChange"])]
    parts.append(rows_sql("acme.vendor_changes", ["change_id", "service_id", "third_party_id", "changed_on", "reviewed"], changes))
    parts.append(ADVISORY)
    return "\n\n".join(parts) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(Path(__file__).with_name("seed-acme-postgres.sql")))
    args = ap.parse_args()
    m = build()
    Path(args.out).write_text(render(m))
    print(f"wrote {args.out}: {len(m['services'])} services, {sum(s['important'] for s in m['services'])} important, "
          f"{len(m['apps'])} applications, {len(m['app_components'])} component rows, {len(m['tests'])} control tests, "
          f"{len(SOURCE_SYSTEMS)} source systems, fingerprint {m['fingerprint'][:12]}")


if __name__ == "__main__":
    main()
