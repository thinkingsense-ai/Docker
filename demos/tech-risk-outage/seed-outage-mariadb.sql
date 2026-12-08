-- Technology risk: payment outage sample, the MariaDB side (database `security`, the IT-risk pack's third-party register). Loads after the IT-risk seed.
-- Everything here is INVENTED. PayLink is a made-up payment processor, not a real company.
-- PayLink is a tier-1 vendor whose last assessment is 438 days old. No application in the Postgres records lists it: only the gateway traffic shows it is used.
USE security;

INSERT INTO vendors VALUES
 (11, 'PayLink Payment Services', 1, 'USA', DATE_SUB(CURDATE(), INTERVAL 438 DAY), 'Medium');
