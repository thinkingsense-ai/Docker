# ACME estate model (Daily Threat Advisory, slice 0a)

ACME is a **fictional** financial services firm. The Thinking Sense Daily Threat Advisory reads public feeds every day and works out what each item would mean for ACME's estate. This folder holds ACME's estate as Postgres data, so the Server can answer estate-wide questions about it in place, and the first standing questions for two scenarios: patch gap and third-party outage.

Nothing here describes a real organisation. Third parties are named by category ("Cloud hosting provider A", "Payments processor"), never as real vendors. People appear only as roles. Software components are real open-source package names, because public vulnerability data refers to them, but their versions are invented.

## Same firm as the website

The 1,240 business services are an exact port of the website's estate generator (`ThinkingSenseWebPages/content/estate.ts`, seed 20261204). Ids, names, business lines, important flags, failing controls, open findings, vendor changes and customer counts are all identical. `test_acme.py` checks this against a fingerprint of the website's own output.

Everything the website does not model (applications, components, platforms, third parties, control-test history, failover tests, roles) comes from a second random stream (seed 20261205). So the extension can change without moving the website's numbers.

| | ACME Financial Group (model 1.0) |
|---|---|
| Business services | 1,240, of which 286 important (23%) |
| Applications | 280 (one per business function and region; tiers share one) |
| Software bill of materials | 24 packages, 2,089 application/component rows |
| Platforms | two public clouds (operated by third parties), two owned data centres, mainframe core |
| Third parties | 8 by category, plus vendor-to-vendor dependencies by region |
| Control test results | 18,600 across 14 source systems, 6 key controls; the latest result matches the website's failing control |
| Failover tests | 760 services |
| Regions | 8 |

Dates are written relative to the day the seed is loaded (`CURRENT_DATE - n`). That keeps the answers the same whichever day it is loaded; a running showcase re-anchors by reloading. `acme.model_info` holds the model version every post states.

## Schemas

- `acme`: the estate (`services`, `applications`, `service_applications`, `components`, `application_components`, `platforms`, `third_parties`, `third_party_dependencies`, `service_third_parties`, `controls`, `control_tests`, `source_systems`, `failover_tests`, `vulnerability_findings`, `vendor_changes`, `roles`, `model_info`). Table and column comments explain each one.
- `advisory`: the feed side (`flaws`, `outages`). From slice 0b on, the feed pipeline fills it. For now it holds two **test fixtures** (`is_fixture = true`, titled "Test fixture, not a real ..."), so the standing questions can be exercised. A fixture must never appear in a published post.

A flaw affects a component version when `introduced_version_key <= version_key < fixed_version_key` (one row per affected release line). Compare `version_key`, not the text.

## Standing questions (`demo-questions-acme.json`)

| Question | Rows on the fixtures |
|---|---|
| What does the ACME model hold? | 1 (1,240 / 286 / 280 / 18,600 / 14 / 8) |
| Which ACME business services run a software component affected by an open exploited flaw? | 141 (44 important) |
| Which important ACME business services run a component affected by an open exploited flaw and missed a patch window in the last 90 days? | 16 |
| Which important ACME business services depend on a third party in an open outage, directly or through another vendor, and when was their failover last tested? | 29 rows (25 services) |

The reference SQL addresses tables as `pg.acme.*` (the all-packs stack's connector naming) and uses no window functions (Server#139). Checked on 2026-12-05 in two ways: through the Server's `/api/query` in the local `abba-swarm` sandbox (set up on app 0.10.28; the running version was not read back) (same rows as plain Postgres), and through Ask as `curator`, which answered the exceptions question from the question bank with 16 rows in 7.6 s.

## Use

```bash
python3 demos/acme-estate/generate.py          # rewrite seed-acme-postgres.sql (commit the result)
python3 -m unittest demos/acme-estate/test_acme.py
```

`abba/local/up.sh` adds `docker-compose.acme.yml` and merges the questions. Postgres runs init files only on a fresh volume. To add ACME to a running sandbox by hand:

```bash
docker exec -i <project>-postgres-1 psql -U postgres -d postgres < demos/acme-estate/seed-acme-postgres.sql
docker exec -i <project>-postgres-1 psql -U postgres -d postgres < demos/acme-estate/grant-acme.sql
```

Then add `acme,advisory` to schema discovery with `PUT /api/config/schema-discovery`. Send `"enabled": true` and the FULL include list: leaving `enabled` out switches discovery off. Finally, add the questions to the bank (merge them into `abba/local/.runtime/demo-questions.json` and run the seed container).

## Not in this slice

The mid-size ACME variant, the cryptographic inventory, and ACME's own AI agents and their approvers are not modelled yet; nor are non-production copies of applications. ACME is not in the cloud charts.
