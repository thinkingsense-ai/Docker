# Technology risk: payment outage sample

A payment processor fails and card payments stop for 74 minutes. The records say the Payment Gateway relies on no outside vendor. This sample
builds the investigation from the FSI technology risk click-through on your own stack:

- **Records against traffic:** the gateway's own traffic shows it called PayLink about 1.2 million times in 30 days. No record lists PayLink against
  it, or against the Card Switch, which also sends PayLink settlement files.
- **Controls against tests:** three controls meant to catch this are recorded as Effective. Their latest imported tests failed.
- **A team of four agents** (watcher, investigator, critic, actor) from the Server's IT-risk swarm template wakes on a vendor status report and works the
  case in shadow.
- **A two-approval decision** on the vendor: escalate, grant a 90-day exception, or accept.

PayLink, the bank's services, applications, traffic, incidents, owners and test results are invented. The control test results are **simulated**, as if
imported from a control testing tool.

## What it adds

MariaDB `security` (`seed-outage-mariadb.sql`): vendor 11, PayLink Payment Services, tier 1, last assessed 438 days ago, rated Medium.

Postgres `risk` (`seed-outage-postgres.sql`), beside the IT-risk pack's tables:

| Table | What it holds |
| --- | --- |
| `risk.gateway_traffic` (new) | Outbound calls per day, application and destination host for 30 days, with the vendor that owns the host (NULL when nobody has matched it). Payment Gateway to `api.paylink.example`: 1,230,000 calls; Card Switch to `settle.paylink.example`: 84,000; one host matched to no vendor |
| `risk.control_tests` (new) | Imported test results (simulated): controls 20, 21 and 22 failed, control 1 passed |
| `risk.vendor_status_reports` (new) | Vendor status-page and news reports; the agent team's watcher wakes on a new row. One older resolved report is seeded |
| `risk.incidents` | Incident 25: Payment Gateway, two days ago, 74 minutes, SEV1, vendor outage |
| `risk.risk_register` | Risk 16: an undeclared payment processor fails and stops card payments |
| `risk.controls` | Controls 20 to 22 (inventory reconciliation, failover to a second processor, outage alerting), all recorded Effective |

`report-outage.sql` adds the PayLink outage report that wakes the agent team. `demo-questions-outage.json` holds six approved questions (category
`it-risk`) and `workflow-outage-exception.json` the decision.

## Approved questions

1. Which applications support Payments Processing, and which vendor does each rely on according to our records?
2. Which outside hosts did our payment applications call in the last 30 days, and do our records list the vendor behind each?
3. Which vendors do our tier-1 applications call that our records do not list against those applications?
4. Which controls are recorded as effective but failed their latest imported test?
5. Which vendors support our tier-1 services, by our records or by the traffic, and when was each last assessed? (Its rows carry `vendor_id`, so each
   offers the decision.)
6. Which payment incidents in the last 90 days were caused by a vendor outage, and how long did each last?

Questions 2, 3 and 5 join Postgres and MariaDB.

## Run it

```bash
docker compose -f docker-compose.yml -f demos/all-packs/docker-compose.packs.yml -f demos/tech-risk-outage/docker-compose.outage.yml up --build
```

On an existing stack (init files run only on a fresh volume), load the two seeds by hand, then restart the app so it sees the new tables' columns, and
run the question seeder with this sample's file:

```bash
docker exec -i <project>-mariadb-1 sh -c 'mariadb -uroot -p"$MARIADB_ROOT_PASSWORD"' < demos/tech-risk-outage/seed-outage-mariadb.sql
docker exec -i <project>-postgres-1 psql -v ON_ERROR_STOP=1 -U postgres -d postgres < demos/tech-risk-outage/seed-outage-postgres.sql
```

## The agent team

The Server ships an IT-risk swarm template, "IT risk: outages to problem records": a watcher, an investigator, a critic and an actor, each handing work
only to the next. Using it makes the four agents as drafts owned by one person:

1. On Ship › Agents (or `POST /api/agents/swarms/templates/use` with `{"template": "it-risk", "workspaceId": "all-data", "owner": "<person>"}`), use
   the template. The person needs the Create agents grant and room for four agents.
2. Give the watcher a rows trigger on the status reports, key `report_id`:
   `SELECT report_id, vendor_name, status, headline FROM pg.risk.vendor_status_reports`
3. Move all four to shadow, wait for the watcher's first look (about a minute), then add the report:

```bash
docker exec -i <project>-postgres-1 psql -U postgres -d postgres < demos/tech-risk-outage/report-outage.sql
```

In shadow nothing is sent or written: each run, each hand-off and the actor's proposed problem record are kept for a person to read.

## The decision: Third-party risk, exception after an outage

`docker-compose.outage-decision.yml` runs `workflow-outage-exception.json` in the app's own workflow engine (commercial edition; no extra services, no
code). It is adapted from `third-party-risk-exception` in the Server's `docs/examples/workflows-it-risk.json`; its facts read the traffic as well as
the records. Start it from a row of question 5. Facts are read as the person who starts it, in their current Workspace; pick one that holds both
`risk` and `security` (`all-data`). Rules:

1. The vendor is in the third-party register.
2. Every application that calls the vendor lists it in our records.
3. A tier-1 vendor was assessed within 365 days.
4. No critical vulnerability is past its patch deadline on the tier-1 applications that use the vendor (by the records or the traffic).
5. The controls on those services passed their latest test.
6. The last assessment did not rate the vendor High (advisory).
7. No vendor outage on those applications in the last 90 days (advisory).

All blocking rules pass: **Accept**. Any fails: **Escalate to the third-party risk committee**. A model, when one is configured, may recommend a 90-day
exception instead, within the guidance in the file; the rules' default is shown beside it. Two different approvers; the person who started the run
cannot approve. The write-back to the GRC system is planned in full and recorded as a dry run.

The app keeps one run per vendor: starting again returns the earlier run, even a finished one. The app reads one manifest file, so to run this beside
another sample's decision, merge their `definitions` lists into one file.

## Checked on 2026-12-08 (local sandbox, app v0.10.33)

- Both seeds loaded on the sandbox. All six reference SQL statements ran through the app (`POST /api/query`, Workspace `all-data`): question 2
  lists PayLink twice as "not in our records" (1,230,000 and 84,000 calls), question 3 returns only PayLink, question 4 the three failed controls.
- The decision, on a second app container with `OMNIGATE_WORKFLOW_ENGINE=local` and the sandbox's local model:
  - **PayLink (11):** rules 2 to 5 failed; the model recommended escalate, citing the three failed controls, two overdue critical patches
    (CVE-2026-1101 and CVE-2026-1177), the two applications that do not list PayLink and the 438-day-old assessment. dana was refused
    (`missing_grant`), a repeat approval by priya was refused, then priya and marcus approved. The dry-run call was
    `POST .../third-parties/11/exceptions`, and the decision record (8 entries) verifies.
  - **Atlas Card Networks (3):** recorded correctly and assessed in time, but escalate: an overdue patch on the Card Switch and the same failed controls
    on Payments Processing.
  - **PeopleWorks HRIS (7, tier 3, no tier-1 use):** every rule passed or did not apply; accept.
- The agent team, on the same second container: the `it-risk` template made the four agents for dana in Workspace `all-data`, the watcher got the rows
  trigger above, all four went to shadow. After `report-outage.sql` the watcher woke and handed PayLink to the investigator ("PayLink Payment Services
  is experiencing an outage..."). The investigator then stopped as **needs escalation**: the step that reads outside text into fields timed out on the
  sandbox's local model (Qwen3-4B on a laptop CPU). A second report gave the same result at the watcher. So the critic, the actor and the drafted
  problem record were **not reached** here; the click-through shows them on a recorded run.

Not done: the agent chain past the investigator (see above; try it with a hosted model), a clean-machine run of the full compose command, cloud charts, a write target for the actor's problem record (ServiceNow), a feed or
status-page poller that fills `vendor_status_reports` (the sample adds the report by hand).

Worth knowing: `day` and `result` are reserved words in the Server's SQL parser, so a column with either name fails every federated question that
reads it. After adding or renaming columns on a running stack, restart the app: it keeps the column list it read at start.
