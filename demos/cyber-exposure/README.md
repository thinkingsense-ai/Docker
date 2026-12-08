# Cyber breach exposure sample

Another firm reports that stolen credentials were used to reach customer data on a cloud data platform. Do we run that platform, do our accounts on it have the gap the
attack went around, do our controls hold, and who decides what to do? This sample answers those questions on invented data for a fictional bank, and drives one
two-person decision. It is the open version of the data behind the cyber breach click-through
(`video-demo/ThinkingSense-Cyber-Breach-ClickThrough.html`), rebuilt from what its screens show. Everything here is invented: no real firm, person or account.

It extends the IT-risk pack, so it needs the IT-risk data (`risk` in Postgres, `security` in MariaDB) underneath.

## What it adds

MariaDB, database `security` (`seed-cyber-mariadb.sql`):

| Table | Rows | What it holds |
| --- | --- | --- |
| `vendors` | +2 | Snowflake (9) and Google Cloud (10), both tier 1 |
| `data_platforms` | 3 | Customer Analytics Warehouse on Snowflake (customer data, configuration extract imported); Cash Forecasting Store on Google Cloud (no extract); Regulatory Data Mart (on premises, not applicable) |
| `platform_accounts` | 7 | Accounts on the warehouse from its configuration extract: sign-in method, second factor, network allow-list, credential age, last sign-in |
| `data_assets` | 4 | What the warehouse holds and whether it is personal data |
| `account_asset_access` | 15 | Which account can read or write which asset |
| `credential_exposures` | 2 | Credentials seen in a threat-intelligence feed (a sample feed) |
| `access_checks` | 8 | Results of harmless sign-in attempts by a separate test harness. The product reads them as evidence; it does not run them |

Postgres, schema `risk` (`seed-cyber-postgres.sql`): application 17 (the warehouse), risk 15 ("Stolen credentials reach customer data on a cloud data platform") and controls
17 and 18, recorded as Effective, and 19, recorded as Partially effective. Dates are relative to the day the databases are created.

What the data is built to show, and what the approved questions return:

- three platforms: one to check, one we cannot check (no extract), one not applicable;
- one account tied to no registered application: `svc-marketing-export`;
- three accounts with the gap: `contractor.patel` (no second factor), `svc-etl-nightly` and `svc-marketing-export` (password sign-in from any address);
- one credential seen in a feed and unresolved: `svc-etl-nightly`;
- two controls recorded as Effective with failed checks: 18 (2 failed) and 17 (1 failed);
- five failed checks through three request paths.

## Approved questions

`demo-questions-cyber.json`: eight questions with reference SQL, category `it-risk`. Tables are addressed `connector.schema.table` (`pg.risk...`, `mdb.security...`) as on
the all-packs stack. "Which vendors host our data platforms?" returns `vendor_id`, so its rows carry the workflow button.

## The decision: Cyber exposure, measures decision

Workflow definition `cyber-measures-decision` in `demos/payment-workflow` (`cyber_rules.py`, `cyber_facts.py`, `cyber_workflow.py`; run id `cyber-<vendor_id>`; key field
`vendor_id`). Facts are read through the app's governed query path. The rules:

1. We run a data platform on this vendor (otherwise not applicable: only escalate).
2. We hold a configuration extract for every platform (advisory). With no extract at all, the account rules are not run, so an unread platform never reads as clean.
3. Every interactive account requires a second factor.
4. Every password-based service account is limited to allow-listed addresses.
5. No service credential is older than 90 days (a demo policy constant).
6. No credential for the platform is in an exposure feed.
7. The access checks passed (advisory).

Any of 3 to 6 failing allows `contain_now` or `escalate`; otherwise `review` or `escalate`. A platform holding customer data needs two different approvers. The person who
started the run, and the AI and automation identities, cannot approve. The recommendation comes from a model when the worker has a model key; without one it comes from the
rules (`rules-only`); either way it is clamped to the allowed actions. Approval writes back as a dry run: the exact call
(`POST /grc/assessments/<platform>/review-required`) is recorded and nothing is sent. Every step goes into the hash-chained decision record.

## Load it

With Docker, on a fresh stack (the free edition is enough for the data and the questions):

```bash
docker compose -f docker-compose.yml -f demos/all-packs/docker-compose.packs.yml -f demos/cyber-exposure/docker-compose.cyber.yml up --build
```

`seed-cyber-questions` approves the eight questions once the app is up, then exits. The Postgres seed is mounted as `03z-cyber.sql` so it runs after `03-it-risk.sql`
(the entrypoint sorts names ignoring the hyphen). The local ABBA sandbox (`abba/local/up.sh`) adds the same file.

The databases run init files only on a fresh volume, so on an existing stack load the seeds by hand, restart the app (it caches the column lists of tables added while it runs, and a cross-source join can then return too few rows), and re-run the
question seeder:

```bash
docker exec -i <project>-mariadb-1 mariadb -uroot -proot < demos/cyber-exposure/seed-cyber-mariadb.sql
docker exec -i <project>-postgres-1 psql -v ON_ERROR_STOP=1 -U postgres -d postgres < demos/cyber-exposure/seed-cyber-postgres.sql
docker restart <project>-omnigate-1
docker start -a <project>-seed-questions-1
```

The workflow needs the commercial edition and the Temporal gateway (`abba/local/up.sh workflow` rebuilds the worker and gateway). The person who starts it needs Start
workflows; the two approvers need Approve workflows.

### Without Temporal: the app's own workflow engine

`workflow-cyber-agentic.json` is the same decision as a definition the app runs itself (`cyber-exposure-measures`; no worker, no gateway, no code). It still needs the
commercial edition. `docker-compose.cyber-decision.yml` mounts the file and sets `OMNIGATE_WORKFLOW_ENGINE=local` and
`OMNIGATE_WORKFLOW_MANIFEST`; add it after `docker-compose.cyber.yml` in the command above.

Facts are SQL run as the person who starts the run, in that person's current Workspace. On a stack where every source sits in a pack Workspace the Default Workspace is
empty, so pick a Workspace that holds `mdb` (for example All data) before starting: otherwise every fact fails, the rules say "Could not be checked" and the run recommends
Contain now. Without a model for workflows the recommendation comes from the rules (Contain now when a blocking rule fails, else Review); with one, the model picks among
the allowed actions using the guidance in the file. The write-back is always a dry run. When the vendor's platform has no configuration extract, rules 3 to 7 report "Not
applicable" and the run recommends Review: nothing has been checked, which is what the reviewer should read.

## Checked on 2026-12-08 (local sandbox, app v0.10.33)

- Every reference SQL ran through `POST /api/query` and returned the rows listed above.
- Signed in as dana, "Which vendors host our data platforms?" matched the approved question; both rows carried the workflow button.
- `cyber-9` (Snowflake) started as dana: `contain_now`, the five failed rules, two approvals required. Dana and a repeat approval by priya were refused; priya and
  marcus approved; the write-back was a dry run; the decision record has six entries and its chain verifies.
- The app's own engine (`workflow-cyber-agentic.json`, a second app container with `OMNIGATE_WORKFLOW_ENGINE=local` and no model): started as dana with All data
  selected, Snowflake gave the same four blocking failures, Contain now, two approvals, the dry-run call `POST .../assessments/1/review-required`; dana and a repeat by
  priya refused, priya and marcus approved, the decision record (8 entries) verifies. Google Cloud (no extract) recommended Review with rules 3 to 7 not applicable.
  Started in the Default Workspace, every fact was refused and the run recommended Contain now.
- Unit tests: `python3 -m unittest tests.test_cyber` in `demos/payment-workflow`.
- Both seeds loaded on fresh MariaDB 11 and Postgres 16 volumes in the compose file's init order (this caught the `03e` ordering bug). The full `docker compose ... up`
  above was not run end to end on a clean machine: the sandbox holds the same ports.

Not done: the cloud charts (no cyber tables there, and the chart copy of the workflow manifest is not synced), reworded or free-form questions, the cyber agent swarm
shown in the click-through (its instructions are not in any repo), and a model-written recommendation (the sandbox worker runs rules-only).
