"""Review decisions on the draft threat model. The draft itself is proposed by rules in the page; a person's review of each assertion is kept here, append-only.
A review names the assertion id and the digest of the text that was reviewed, so a changed assertion is never read as still reviewed. The reviewer is the signed-in
person, never a field in the request. Nothing here proposes, grades or edits an assertion."""
import json, os, re, threading, time

DECISIONS = ("accepted", "rejected", "needs_evidence")
NEEDS_REASON = ("rejected", "needs_evidence")
ID_RE = re.compile(r"^[A-Za-z0-9:_.|\- ]{1,200}$")
DIGEST_RE = re.compile(r"^[0-9a-f]{8,64}$")
MAX_REASON = 500


class Store:
    def __init__(self, path=None):
        self.path, self.lock, self.rows = path, threading.Lock(), []
        if path and os.path.isfile(path):
            for line in open(path):
                try: self.rows.append(json.loads(line))
                except ValueError: continue

    def check(self, body):
        if not isinstance(body, dict): raise ValueError("A review must be an object.")
        aid, dec, dig, reason = body.get("id"), body.get("decision"), body.get("digest"), body.get("reason", "")
        if not isinstance(aid, str) or not ID_RE.match(aid): raise ValueError("id is not a valid assertion id.")
        if dec not in DECISIONS: raise ValueError("decision must be one of: %s." % ", ".join(DECISIONS))
        if not isinstance(dig, str) or not DIGEST_RE.match(dig): raise ValueError("digest must be the hex digest of the assertion text that was reviewed.")
        if reason is None: reason = ""
        if not isinstance(reason, str) or len(reason) > MAX_REASON: raise ValueError("reason must be text of at most %d characters." % MAX_REASON)
        reason = reason.strip()
        if dec in NEEDS_REASON and not reason: raise ValueError("A reason is required to reject an assertion or ask for more evidence.")
        return aid, dec, dig, reason

    def record(self, user, body):
        aid, dec, dig, reason = self.check(body)
        with self.lock:
            row = {"n": len(self.rows) + 1, "at": int(time.time() * 1000), "by": user, "id": aid, "decision": dec, "digest": dig, "reason": reason}
            if self.path:
                with open(self.path, "a") as f: f.write(json.dumps(row) + "\n")
            self.rows.append(row)
        return row

    def latest(self):
        """The newest review of each assertion, and how many reviews it has had."""
        with self.lock:
            out = {}
            for r in self.rows:
                prev = out.get(r["id"]); out[r["id"]] = dict(r, reviews=(prev["reviews"] if prev else 0) + 1)
            return out

    def history(self, aid):
        with self.lock: return [r for r in self.rows if r["id"] == aid]
