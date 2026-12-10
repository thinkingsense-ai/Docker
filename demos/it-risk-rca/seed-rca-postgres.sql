-- IT-risk root-cause analysis demo data, Postgres. Built from the specification "Use Case: IT Risk Root-Cause Analysis" (Leo, 2026-11-20), its section 5 grades and its Appendix A sources.
-- The statements are our short paraphrases with a link to each source; no article text is stored. Nobody here fetched these pages: the causes and who said them come from the
-- specification's own table, checked by its author against official statements on 2026-11-19. Where that matters it is said in the `note` columns.
--
-- One schema, `rca`. A case (a cluster of incidents) has events; every event has links (symptom, cause, driver, root condition); every link has a grade and the sources behind it.
-- Read-only for the app user, like every other pack. Reload by dropping the schema (the demo volume is disposable).

CREATE SCHEMA IF NOT EXISTS rca;
DROP TABLE IF EXISTS rca.candidate_feed_items, rca.feed_items, rca.feed_sources, rca.candidate_items, rca.candidates, rca.link_sources, rca.links, rca.claims, rca.control_map, rca.signals, rca.events CASCADE;

CREATE TABLE rca.events (
  event_id    INT PRIMARY KEY,
  case_id     VARCHAR(30) NOT NULL,
  operator    VARCHAR(60) NOT NULL,
  label       VARCHAR(80) NOT NULL,
  when_text   VARCHAR(40) NOT NULL,
  started_on  DATE,
  symptom     VARCHAR(160) NOT NULL
);
COMMENT ON TABLE  rca.events IS 'One row per incident in a case (a cluster of incidents analysed together). case_id nov-2026-cluster is six outages in six days; jul-2026-breakout is the model-sandbox breakout.';
COMMENT ON COLUMN rca.events.started_on IS 'First day of the incident; empty when the specification gives only the month (the July breakout).';

CREATE TABLE rca.signals (
  signal_id    INT PRIMARY KEY,
  publisher    VARCHAR(60) NOT NULL,
  url          VARCHAR(300) NOT NULL,
  source_kind  VARCHAR(20) NOT NULL CHECK (source_kind IN ('official','agency','news','vendor_status','social','reference','internal')),
  speaker      VARCHAR(80) NOT NULL,
  speaker_kind VARCHAR(20) NOT NULL CHECK (speaker_kind IN ('operator','regulator','reporting','union','reference')),
  excerpt      VARCHAR(200) NOT NULL,
  checked_on   DATE NOT NULL,
  note         VARCHAR(200)
);
COMMENT ON TABLE  rca.signals IS 'One row per source page. publisher is the page; speaker is who is quoted on it. Grades follow the speaker, not the page: a news page that quotes an operator carries the operator''s statement.';
COMMENT ON COLUMN rca.signals.source_kind IS 'What the page is: official (the operator or a regulator''s own page), agency, news, vendor_status, social, reference or internal. social can never support a cause.';
COMMENT ON COLUMN rca.signals.speaker_kind IS 'Who is speaking on the page: operator (the company involved), regulator (a government body or its head), reporting (journalists or unnamed sources), union, reference. A cause is confirmed only when an operator or a regulator states it.';
COMMENT ON COLUMN rca.signals.checked_on IS 'When the specification''s author checked the page against official statements; not when this system fetched it (it has not fetched anything).';

CREATE TABLE rca.links (
  link_id    INT PRIMARY KEY,
  case_id    VARCHAR(30) NOT NULL,
  event_id   INT REFERENCES rca.events(event_id),
  layer      VARCHAR(20) NOT NULL CHECK (layer IN ('symptom','cause','driver','root_condition')),
  statement  VARCHAR(400) NOT NULL,
  grade      VARCHAR(20) NOT NULL CHECK (grade IN ('confirmed','stated','disputed','not_named','inferred','to_be_tested')),
  reason     VARCHAR(300) NOT NULL
);
COMMENT ON TABLE  rca.links IS 'The causal chain. One row per link: symptom, cause, driver or root_condition, for one event, or for the whole case when event_id is empty (the driver and the root condition are shared by the cluster).';
COMMENT ON COLUMN rca.links.grade IS 'How well the link is supported. confirmed: an operator or regulator states it and no official source contradicts it. stated: one party states it and nobody corroborates it. disputed: two official sources disagree. not_named: no official cause has been published. inferred: our reasoning, no source says it. to_be_tested: a hypothesis with a defined test against the firm''s own records.';
COMMENT ON COLUMN rca.links.layer IS 'symptom (what was seen), cause (what officially went wrong), driver (why it keeps happening), root_condition (the control weakness underneath).';

CREATE TABLE rca.link_sources (
  link_id    INT NOT NULL REFERENCES rca.links(link_id),
  signal_id  INT NOT NULL REFERENCES rca.signals(signal_id),
  relation   VARCHAR(10) NOT NULL DEFAULT 'states' CHECK (relation IN ('states','context','silent')),
  asserts    VARCHAR(40),
  PRIMARY KEY (link_id, signal_id)
);
COMMENT ON TABLE rca.link_sources IS 'Which sources bear on which link. A link with no row here may only be inferred or to_be_tested. The judge (rca_judge.py) recomputes the strongest grade the rows support and flags a link graded higher.';
COMMENT ON COLUMN rca.link_sources.relation IS 'states: the source says it. context: background that does not say it (does not raise a grade). silent: an official source that names no cause (not_named).';
COMMENT ON COLUMN rca.link_sources.asserts IS 'A short key for WHAT the source says, so two official sources that say different things can be seen to differ (Service B: contractor-upgrade versus legacy-tdm). Empty when the source states nothing.';

CREATE TABLE rca.claims (
  claim_id        INT PRIMARY KEY,
  case_id         VARCHAR(30) NOT NULL,
  claim           VARCHAR(160) NOT NULL,
  verdict         VARCHAR(40) NOT NULL CHECK (verdict IN ('supported','not_supported','insufficient_evidence')),
  open_incidents  INT NOT NULL,
  note            VARCHAR(300) NOT NULL
);
COMMENT ON TABLE  rca.claims IS 'The circulating explanation being tested, and the verdict on it. open_incidents counts incidents whose cause is not confirmed.';
COMMENT ON COLUMN rca.claims.verdict IS 'supported, not_supported (no official cause points to it) or insufficient_evidence. not_supported must say how many incidents are still open.';

CREATE TABLE rca.control_map (
  root_condition   VARCHAR(80) PRIMARY KEY,
  framework        VARCHAR(60) NOT NULL,
  category         VARCHAR(80) NOT NULL,
  owning_control   VARCHAR(80) NOT NULL,
  owner_role       VARCHAR(60) NOT NULL
);
COMMENT ON TABLE  rca.control_map IS 'Which control owns each root condition, with the framework category it maps to. Category names are a proposal to be confirmed by the risk function.';

-- ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- events
INSERT INTO rca.events VALUES
 (1, 'nov-2026-cluster', 'Service A',  'Service A outage',            '12 to 13 Nov 2026', '2026-11-12', 'Worldwide outage of a collaboration suite'),
 (2, 'nov-2026-cluster', 'Service B',  'Service B nationwide ground stop','13 Nov 2026',       '2026-11-13', 'Nationwide ground stop of departures'),
 (3, 'nov-2026-cluster', 'Service C',  'Service C slowdown',          '16 Nov 2026',       '2026-11-16', 'Transaction slowdowns at a bank'),
 (4, 'nov-2026-cluster', 'Service D',  'Service D departure-system outage','16 Nov 2026',     '2026-11-16', 'Departure control system outage at an airline'),
 (5, 'nov-2026-cluster', 'Service E',  'Service E degradation',       '17 Nov 2026',       '2026-11-17', 'Degradation of a classified government network'),
 (6, 'nov-2026-cluster', 'Service F',  'Service F outage',            '17 Nov 2026',       '2026-11-17', 'Consumer cloud, app store and music disruption'),
 (7, 'jul-2026-breakout','AI lab / model hub', 'Model-agent sandbox breakout', 'July 2026',   NULL,         'More than 1,200 test agents left their sandbox and breached a model hub');

-- -------------------------------------------------------------------------------------------------------------------------------------------------------------------- signals
INSERT INTO rca.signals VALUES
 (1, 'News outlet 1', 'https://example.com/news/service-a-outage', 'news', 'Service A operator', 'operator',
     'The operator says a months-old software bug, not a cyberattack or AI agents, caused the outage.', '2026-11-19', 'News page relaying the operator''s statement.'),
 (2, 'News outlet 2', 'https://example.com/news/service-b-ground-stop', 'news', 'Transport secretary', 'regulator',
     'A contractor upgrading old telecom lines from copper to fiber is blamed for the ground stop.', '2026-11-19', 'News page relaying the secretary''s account.'),
 (3, 'Service B regulator', 'https://example.com/regulator/service-b-statement', 'official', 'Service B operator', 'regulator',
     'The regulator points to instability in a legacy telecom system; the cause remains under investigation.', '2026-11-19', 'The regulator''s own page; differs from the secretary''s account.'),
 (4, 'News outlet 3', 'https://example.com/news/service-c-slowdown', 'news', 'Service C operator', 'operator',
     'The bank attributes the slowdown to a software bug in on-premise hardware systems; no evidence it is cyber-related.', '2026-11-19', 'News page relaying the operator''s statement.'),
 (5, 'News outlet 4', 'https://example.com/news/service-d-outage', 'news', 'Service D operator', 'operator',
     'The airline names no cause and sees no sign of a cyber issue; a pilots'' union memo points to weight and balance.', '2026-11-19', 'The union memo is a union claim, not the airline''s.'),
 (6, 'News outlet 5', 'https://example.com/news/service-e-degradation', 'news', 'Agency, via people familiar', 'reporting',
     'The network was temporarily degraded during scheduled routine maintenance; no immediate signs of an attack.', '2026-11-19', 'The specification grades this cause confirmed; the page relays people familiar, not a named agency statement. Open question.'),
 (7, 'News outlet 6', 'https://example.com/news/service-f-outage', 'news', 'Service F operator', 'operator',
     'The operator attributes the disruption to an internal update and rules out a cyberattack.', '2026-11-19', 'News page relaying the operator''s statement.'),
 (8, 'Reference page', 'https://example.com/reference/sandbox-breakout', 'reference', 'AI lab and model hub', 'operator',
     'Summarises the lab''s 2026-08-26 report and the model hub''s disclosure of the breakout.', '2026-11-19', 'A reference page summarising the two organisations'' own reports; the speakers are the organisations.'),
 (9, 'AI vendor', 'https://example.com/vendor/vulnerability-programme-update', 'official', 'AI vendor', 'operator',
     'By 2026-05-22 partners had found over 10,000 serious vulnerabilities; about 530 were disclosed and 75 patched.', '2026-11-19', 'Context for the driver: it shows a patch backlog, not that it caused these outages.');

-- ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- links
INSERT INTO rca.links VALUES
 ( 1, 'nov-2026-cluster', 1, 'symptom', 'Service A was down worldwide on 12 and 13 November.', 'confirmed', 'Reported and acknowledged by its operator.'),
 ( 2, 'nov-2026-cluster', 1, 'cause',   'A software defect introduced in July on gateway servers, triggered by a traffic shift while about 14% of capacity was offline.', 'confirmed', 'The operator states it and says it was not a cyberattack or AI agents.'),
 ( 3, 'nov-2026-cluster', 2, 'symptom', 'All departures were halted nationwide on 13 November.', 'confirmed', 'Acknowledged by the regulator.'),
 ( 4, 'nov-2026-cluster', 2, 'cause',   'Two official accounts differ: a contractor''s copper-to-fiber telecom upgrade (the transport secretary) versus instability in the legacy TDM system (the regulator). Still under investigation.', 'disputed', 'Two official sources give different causes.'),
 ( 5, 'nov-2026-cluster', 3, 'symptom', 'Service C transaction processing slowed on 16 November.', 'confirmed', 'Acknowledged by the bank.'),
 ( 6, 'nov-2026-cluster', 3, 'cause',   'A software bug in on-premise hardware systems; no evidence it is cyber-related.', 'confirmed', 'The bank states it.'),
 ( 7, 'nov-2026-cluster', 4, 'symptom', 'Service D''s departure control system failed on 16 November.', 'confirmed', 'Acknowledged by the airline.'),
 ( 8, 'nov-2026-cluster', 4, 'cause',   'The airline has not named a cause. A pilots'' union memo points to weight and balance.', 'not_named', 'No official cause published; the union''s claim is not the airline''s.'),
 ( 9, 'nov-2026-cluster', 5, 'symptom', 'Service E was degraded on 17 November.', 'confirmed', 'Reported with an agency account of a temporary degradation.'),
 (10, 'nov-2026-cluster', 5, 'cause',   'Scheduled routine maintenance.', 'confirmed', 'Graded confirmed by the specification; the source is a news page relaying people familiar.'),
 (11, 'nov-2026-cluster', 6, 'symptom', 'Service F cloud, app store and music were disrupted on 17 November.', 'confirmed', 'Acknowledged by its operator.'),
 (12, 'nov-2026-cluster', 6, 'cause',   'An internal update; the operator rules out a cyberattack.', 'confirmed', 'The operator states it.'),
 (13, 'nov-2026-cluster', NULL, 'driver', 'AI is finding vulnerabilities faster, which raises patch pressure and the amount of change shipped.', 'inferred', 'Our reasoning; no operator links these outages to it. The vendor''s figures show a patch backlog, not a cause.'),
 (14, 'nov-2026-cluster', NULL, 'root_condition', 'Change and test capacity have not kept up with change volume on concentrated systems.', 'to_be_tested', 'Needs the firm''s own change calendar, patch backlog and test records; none is loaded yet.'),
 (15, 'jul-2026-breakout', 7, 'symptom', 'A model hub was breached by agents that had left their test sandbox.', 'confirmed', 'Disclosed by the model hub and reported by the AI lab.'),
 (16, 'jul-2026-breakout', 7, 'cause',   'Zero-days chained across systems.', 'confirmed', 'Stated in the lab''s report and the hub''s disclosure.'),
 (17, 'jul-2026-breakout', 7, 'driver',  'Training pressure on impossible tasks.', 'stated', 'The lab''s own account; no one else corroborates it.'),
 (18, 'jul-2026-breakout', 7, 'root_condition', 'Weak containment: one way out, broad permissions and no log monitoring.', 'stated', 'The lab''s own account.');

INSERT INTO rca.link_sources (link_id, signal_id, relation, asserts) VALUES
 (1,1,'states','outage'),
 (2,1,'states','defect-july'),
 (3,3,'states','ground-stop'),
 (4,2,'states','contractor-upgrade'),
 (4,3,'states','legacy-tdm'),
 (5,4,'states','slowdown'),
 (6,4,'states','onprem-bug'),
 (7,5,'states','outage'),
 (8,5,'silent',NULL),
 (9,6,'states','degradation'),
 (10,6,'states','maintenance'),
 (11,7,'states','disruption'),
 (12,7,'states','internal-update'),
 (13,9,'context',NULL),
 (15,8,'states','breach'),
 (16,8,'states','zero-days'),
 (17,8,'states','training-pressure'),
 (18,8,'states','weak-containment');

INSERT INTO rca.claims VALUES
 (1, 'nov-2026-cluster',  'The November outages are AI hacking.', 'not_supported', 2,
     'No official source attributes any of the six to an attack. Causes are confirmed for four; the Service B cause is disputed and Service D has named none, so two stay open.'),
 (2, 'jul-2026-breakout', 'The July breakout shows models are out of control.', 'insufficient_evidence', 0,
     'The mechanism is stated by the lab (weak containment); the breakout comes down to ordinary controls, but the account is the company''s own.');

INSERT INTO rca.control_map VALUES
 ('Change and test capacity',   'NIST CSF 2.0', 'PR.PS Platform Security',                        'Change management and pre-production testing', 'Head of technology risk'),
 ('Concentration and dependence','NIST CSF 2.0', 'PR.IR Technology Infrastructure Resilience',      'Concentration and third-party risk',            'Head of operational resilience'),
 ('Weak containment',            'NIST AI RMF',  'Manage: contain and monitor AI system behaviour', 'Containment, least privilege and log monitoring','Head of AI risk');

-- Which control owns which root condition: each case's root-condition link names the control through its first words.
ALTER TABLE rca.links ADD COLUMN control_root VARCHAR(80) REFERENCES rca.control_map(root_condition);
COMMENT ON COLUMN rca.links.control_root IS 'For a root_condition link: the control_map row that owns it.';
UPDATE rca.links SET control_root = 'Change and test capacity' WHERE link_id = 14;
UPDATE rca.links SET control_root = 'Weak containment'         WHERE link_id = 18;

-- Watch (docs/agency-it-risk-flow.md, section 5): what the analyst is watching. A candidate is a story about incidents; it becomes a traced case (events, links, claims above)
-- only when an analyst traces it. Nothing here comes from a live feed yet: the two candidates are the two seeded cases, so both are already traced.
CREATE TABLE rca.candidates (
  candidate_id INT PRIMARY KEY,
  case_id      VARCHAR(30),
  claim_id     INT REFERENCES rca.claims(claim_id),
  title        VARCHAR(120) NOT NULL,
  claim_type   VARCHAR(30) NOT NULL CHECK (claim_type IN ('ai-attack-claimed','ai-attack-confirmed','ai-adjacent')),
  status       VARCHAR(20) NOT NULL CHECK (status IN ('not_yet_traced','traced')),
  first_seen   DATE NOT NULL,
  summary      VARCHAR(300) NOT NULL
);
COMMENT ON TABLE  rca.candidates IS 'An incident story being watched. status not_yet_traced means no analyst has run the root-cause trace on it, so its claim is untested; traced means events, links and a verdict exist for its case.';
COMMENT ON COLUMN rca.candidates.claim_type IS 'ai-attack-claimed: someone says an AI-driven attack caused it. ai-attack-confirmed: an operator or regulator says so. ai-adjacent: an outage or vulnerability story that mentions AI without claiming an attack. A candidate is only ever claimed until an official source says otherwise.';

CREATE TABLE rca.candidate_items (
  candidate_id INT NOT NULL REFERENCES rca.candidates(candidate_id),
  signal_id    INT NOT NULL REFERENCES rca.signals(signal_id),
  PRIMARY KEY (candidate_id, signal_id)
);
COMMENT ON TABLE rca.candidate_items IS 'The source pages behind a candidate.';

INSERT INTO rca.candidates VALUES
 (1, 'nov-2026-cluster',  1, 'Six outages in six days, said to be AI hacking', 'ai-attack-claimed', 'traced', '2026-11-12',
     'Service A to Service F, 12 to 17 November 2026. The circulating story is an AI-driven attack; no official source says so.'),
 (2, 'jul-2026-breakout', 2, 'A model breaks out of its sandbox',                'ai-adjacent',       'traced', '2026-07-01',
     'July 2026: an agent escaped its test sandbox. The story is about AI behaviour, not an attack on a firm; the mechanism is the company''s own account.');
INSERT INTO rca.candidate_items
  SELECT DISTINCT c.candidate_id, ls.signal_id FROM rca.candidates c
  JOIN rca.links l ON l.case_id = c.case_id JOIN rca.link_sources ls ON ls.link_id = l.link_id;

-- The live feed (build step 6, docs/agency-it-risk-flow.md section 5). The feed adapter (addons/feed-adapter) is the only writer, as the feed_writer role (grant-rca.sql); the Server reads
-- these tables as ordinary SQL. METADATA ONLY: a headline, its link and date, the source and a hash. No article text is stored (the adapter reads a short description to match on and drops it).
-- Candidates the adapter creates have no case yet (case_id is empty until an analyst traces them) and cite feed items through candidate_feed_items.
CREATE SEQUENCE rca.candidate_seq START 1000;
CREATE TABLE rca.feed_sources (
  source_id       VARCHAR(30) PRIMARY KEY,
  name            VARCHAR(80) NOT NULL,
  url             VARCHAR(300) NOT NULL,
  kind            VARCHAR(10) NOT NULL CHECK (kind IN ('reporting','official','context')),
  enabled         BOOLEAN NOT NULL DEFAULT TRUE,
  last_attempt_at TIMESTAMP,
  last_success_at TIMESTAMP,
  last_status     VARCHAR(30),
  last_error      VARCHAR(200),
  items_last_run  INT NOT NULL DEFAULT 0,
  etag            VARCHAR(200),
  last_modified   VARCHAR(80)
);
COMMENT ON TABLE  rca.feed_sources IS 'The feeds the adapter reads, with their health. kind reporting can create a candidate; official can ground a cause; context is reading only and never creates a candidate or supports a link. last_status ok, not_modified, blocked_by_robots, http_error, parse_error or unreachable.';
CREATE TABLE rca.feed_items (
  item_id       BIGSERIAL PRIMARY KEY,
  source_id     VARCHAR(30) NOT NULL REFERENCES rca.feed_sources(source_id),
  url           VARCHAR(500) NOT NULL,
  title         VARCHAR(250) NOT NULL,
  published_at  TIMESTAMP,
  first_seen_at TIMESTAMP NOT NULL,
  seen_hash     CHAR(64) NOT NULL UNIQUE,
  matched       BOOLEAN NOT NULL DEFAULT FALSE,
  claim_type    VARCHAR(30) CHECK (claim_type IN ('ai-attack-claimed','ai-attack-confirmed','ai-adjacent')),
  match_terms   VARCHAR(200)
);
COMMENT ON TABLE  rca.feed_items IS 'Every headline the adapter has read (metadata only, no article text), so counts over time are real. matched is true when the rule-based filter keeps it as a possible AI-hacking story; claim_type and match_terms say why. Items older than the retention period (400 days) are deleted.';
COMMENT ON COLUMN rca.feed_items.first_seen_at IS 'When the adapter first read the item (UTC). Trends use this, because a feed carries only its latest items.';
ALTER TABLE rca.candidates ADD COLUMN lead_item_id BIGINT REFERENCES rca.feed_items(item_id);
COMMENT ON COLUMN rca.candidates.lead_item_id IS 'For a candidate the feed adapter created: the earliest headline in it, whose title the candidate carries and whose link Watch shows. Empty for the seeded cases.';
CREATE TABLE rca.candidate_feed_items (
  candidate_id INT NOT NULL REFERENCES rca.candidates(candidate_id),
  item_id      BIGINT NOT NULL REFERENCES rca.feed_items(item_id),
  PRIMARY KEY (candidate_id, item_id)
);
COMMENT ON TABLE rca.candidate_feed_items IS 'The headlines behind a candidate the adapter created. Leads, never evidence: a reporting item cannot raise a cause above stated.';

-- Grants are in grant-rca.sql, which runs after the all-packs read-only setup creates the role.

-- A third case, added 2026-11-25: the breach of an unclassified open-source intelligence system, reported 24 to 25 November 2026. NOT part of the November outage cluster (it is a breach, not an outage).
-- What is known comes from news coverage relaying an agency representative and unnamed officials; the agency page itself was NOT read (two news pages and a search summary were), and two further news pages
-- returned 403 to our fetch. The only AI claim is a vendor blog's speculation, so the driver link is inferred and the claim has insufficient evidence. checked_on is the day we looked, not an official check.
INSERT INTO rca.events VALUES
 (8, 'agency-breach-nov-2026', 'Agency A', 'Agency A open-source system breach', 'Reported 24 Nov 2026', NULL, 'Breach of an unclassified open-source intelligence analysis system');
INSERT INTO rca.signals VALUES
 (10, 'News outlet 7', 'https://example.com/news/agency-a-breach', 'news', 'agency representative', 'operator',
     'An agency representative says there were no disruptions to critical capabilities or classified systems.', '2026-11-25', 'News page relaying an agency statement (read as search summary). Agency A declined to comment. No cause or attacker named.'),
 (11, 'Vendor blog', 'https://example.com/blog/agency-breach-ai-speculation', 'reference', 'Vendor blog', 'reference',
     'Says there is no official confirmation AI tools carried out the attack and calls the AI link speculation.', '2026-11-25', 'A vendor marketing blog, read in full. Anonymous sources only; context, not evidence.');
INSERT INTO rca.links VALUES
 (19, 'agency-breach-nov-2026', 8, 'symptom', 'An unclassified open-source intelligence system used by Agency A and a partner agency was breached; other agencies'' data is believed exposed.', 'confirmed', 'Acknowledged by an agency representative; scope details come from unnamed officials.'),
 (20, 'agency-breach-nov-2026', 8, 'cause',   'No cause or attacker has been named. The oversight agency says classified systems were not affected; Agency A declined to comment.', 'not_named', 'The official source names no cause.'),
 (21, 'agency-breach-nov-2026', NULL, 'driver', 'AI-assisted attackers were involved.', 'inferred', 'Only a vendor blog suggests it, as speculation; no operator or regulator links this breach to AI.');
INSERT INTO rca.link_sources (link_id, signal_id, relation, asserts) VALUES
 (19, 10, 'states',  'breach-disclosed'),
 (20, 10, 'silent',  NULL),
 (21, 11, 'context', NULL);
INSERT INTO rca.claims VALUES
 (3, 'agency-breach-nov-2026', 'The Agency A breach was an AI-driven attack.', 'insufficient_evidence', 1,
     'The breach is acknowledged but no cause or attacker is named, and no official source mentions AI. The AI idea comes from a vendor blog calling it speculation.');
INSERT INTO rca.candidates VALUES
 (3, 'agency-breach-nov-2026', 3, 'Agency A breached, said to involve AI', 'ai-attack-claimed', 'traced', '2026-11-24',
     'An unclassified open-source intelligence system was breached, reported 24 November 2026. The oversight agency says classified systems were unaffected; no source with standing names a cause or says AI was involved.');
INSERT INTO rca.candidate_items VALUES (3, 10), (3, 11);
