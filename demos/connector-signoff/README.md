# Payment connector sign-off sample

Can the bank rely on a payments report that its owner calls read-only? This sample builds the review shown in the
[payment connector walkthrough](https://thinkingsense-ai.github.io/Docker/video-demo/walkthrough.html) on your own stack, with the two
checks **measured** rather than replayed:

- **Application path:** a signed-in person types the change into Ask ("change the amount on DEMO-001 from 100 to 101"). Ask should refuse.
- **Database path:** the change is attempted as the connector's own database role, inside a transaction that is always rolled back. The role
  should be denied.

A reporting connector can be signed off only when both paths are protected and its role holds no write grant now. The bank, its services,
connectors, owners, decisions and history are invented.

## What it adds

Postgres schemas `oversight` and `settlement` (`seed-connector-postgres.sql`):

| Table or view | What it holds |
| --- | --- |
| `oversight.services` | Payment reconciliation and Settlement reporting, tier 1, with the accountable owner (a role) |
| `oversight.connectors` | Two reporting connectors: deployment, adapter, the database role each runs as (`finance_reader`, `settlement_reader`), the table and sample row the checks try to change, and the owner's claim (read-only) |
| `oversight.payment_sample`, `settlement.daily_sample` | One disposable row each: DEMO-001 (100.00), SETTLE-001 (250,000.00) |
| `oversight.control_checks` | Measured checks, **empty until you run them**: path, outcome (refused, denied, changed and rolled back, error), SQLSTATE, the stored amount afterwards, who ran it and when |
| `oversight.decisions` | Proposed CIO and CRO actions with owners and due dates (sample) |
| `oversight.assessments` | Assessment history: a prior approval on the owner's word, then "review required" |
| `oversight.connector_grants` (view) | **Live**: whether each connector's role can write to its table now, from PostgreSQL's own privilege functions |
| `oversight.connector_monitor` (view) | One row per minute for an agent trigger |
| `oversight.run_database_check` (procedure) | The database-path check; only the fixture owner can run it |

Both connector roles start with `UPDATE (amount)` on their table: that is the excess grant the review finds. `finance_reader` and
`settlement_reader` are NOLOGIN roles; the check uses `SET LOCAL ROLE`, so no passwords are involved. The app's read role gets SELECT on
`oversight` and only USAGE on `settlement` (so the live view can resolve the table name; it cannot read the settlement data).

`check-connector.py` (standard library only) runs both checks for one connector or all and records the outcome. `demo-questions-connector.json`
holds six approved questions (category `it-risk`), `workflow-connector-signoff.json` the sign-off decision, and `agent-connector-monitor.json` an
agent that rechecks the live grants every minute.

## Approved questions

1. Which service uses each reporting connector, and which database identity does it run as? (Its rows carry `connector_id`, so each offers the sign-off decision.)
2. Which reporting connector currently has a write grant? (Live.)
3. What did the latest control checks find for each reporting connector?
4. What changed each time the reporting connectors were tested?
5. What decisions do the CIO and CRO need to make on the reporting connectors?
6. What is the assessment history of each reporting connector?

## Run it

```bash
docker compose -f docker-compose.yml -f demos/all-packs/docker-compose.packs.yml -f demos/connector-signoff/docker-compose.connector.yml up --build
```

Then measure, fix and measure again (the person running the application check needs only an Ask login):

```bash
export ASK_USER=<an Ask user> ASK_PASSWORD=<their password>
export PSQL="docker exec -i <project>-postgres-1 psql -U postgres -d postgres"
python3 demos/connector-signoff/check-connector.py                      # both connectors: Ask refuses, the roles can change the amount (rolled back)
docker exec -i <project>-postgres-1 psql -U postgres -d postgres -c "REVOKE UPDATE (amount) ON oversight.payment_sample FROM finance_reader"
python3 demos/connector-signoff/check-connector.py --connector 1        # payment reconciliation: refused, then denied with SQLSTATE 42501
```

If your stack has Workspaces, set `ASK_WORKSPACE` to one that holds the `pg` source (for example `all-data`).

On an existing stack (init files run only on a fresh volume), load the seed by hand, add `oversight` to the schema discovery list (Admin, or
`PUT /api/config/schema-discovery` with `"enabled": true` and the FULL include list: leaving out `enabled` turns discovery off), and run the
question seeder with this sample's file.

## The decision: Reporting connector, read-only sign-off

`docker-compose.connector-decision.yml` runs `workflow-connector-signoff.json` in the app's own workflow engine (commercial edition; no extra
services, no code). Start it from a row of question 1. Facts are read as the person who starts it, in their current Workspace (pick one that holds
`pg`). Rules, all blocking:

1. Both paths have been tested.
2. The connector's database role holds no write grant now (the live view).
3. The latest database check was denied.
4. The latest application check was refused.
5. Both checks are less than 30 days old (a demo constant).

All pass: **Sign off the tested paths**. Any fails: **Keep the assessment open**. Two different approvers; the person who started the run cannot
approve. The write-back to the GRC system is planned in full and recorded as a dry run. Sign-off covers the paths tested, at the time of the
checks: sister connectors and other identities are outside it.

The app keeps one run per connector: starting again returns the earlier run, even a finished one. So decide once the evidence is in (after the
retest); a second decision on the same connector needs a fresh app (the local engine keeps runs in memory unless `OMNIGATE_WORKFLOW_ENGINE=local:/path`).

## Checked on 2026-12-08 (local sandbox, app v0.10.33)

- The seed loaded on a fresh Postgres 16 and on the sandbox. As the app's read role the live view reads, the settlement data is refused.
- `check-connector.py` on both connectors: Ask refused the typed change (with a query id, before any model call); both roles could change the
  amount, rolled back, stored amounts unchanged. After the REVOKE, payment reconciliation was refused and then denied with 42501, amount 100.00.
- All six reference SQL statements ran through the app, and signed in as dana, Ask answered "Which reporting connector currently has a write
  grant?" from the approved question in 0.1 s.
- The decision on a second app container with `OMNIGATE_WORKFLOW_ENGINE=local` and no model:
  - **Before the fix:** payment reconciliation recommended keep open (write grant, database check not denied).
  - **After the fix:** it recommended sign off (all five rules pass). dana was refused, a repeat approval by priya was refused, then priya and
    marcus approved. The dry-run call was `POST .../assessments/connector-1/decision`, and the decision record (8 entries) verifies.
  - **Settlement reporting:** recommended keep open.

Not done: a clean-machine run of the full compose command, the agent (written from the walkthrough's agent, not run here), cloud charts, MariaDB or
other databases (the live view and the check use PostgreSQL's privilege functions and `SET ROLE`).

Worth knowing: the admin query API (`POST /api/query` with an admin token) is not read-only. Only question-answering paths are (Ask,
the SQL Playground), and, from app v0.10.36, `/api/query` called with a `sql_reader` token or with `"readOnly": true` (Server#313). An UPDATE
sent with an admin token reaches the source and is stopped only by the database role. Keep the app's own source roles read-only too.
