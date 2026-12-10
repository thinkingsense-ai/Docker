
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
