"""python3 -m unittest discover -s addons/thinking-layer/tests   (from the repository root). A fake OmniGate Server stands in; nothing here is a measurement of the real one."""
import http.client, json, os, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
import adapters, app, decisions, threat, tools, uploads
from upstream import Upstream

class Fake:
    prop_posts = []; agents_off = False; agent_cases = []; agent_view = {}; agent_swarms = []
    sso = True; sso_hosts = []; simple_posts = []; simple_refuse = None; server_uploads = []; upload_refuse = None
    cancels = []; namespaces = [{"id": "treasury", "name": "Treasury"}]; packs = [{"id": "bom"}]; ask_posts = []; ns_posts = []; ask_status = 200; can_upload = True; user_ns = {}; wf_off = False; wf_refuse = None; wf_posts = []; decisions_route = False; edition = None; starters_need_default = False; starter_calls = 0

class FakeServer(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _j(self, code, o, extra=()):
        b = json.dumps(o).encode(); self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        for k, v in extra: self.send_header(k, v)
        self.end_headers(); self.wfile.write(b)
    COOKIES = {"srv-cookie": "alice", "srv-bob": "bob", "srv-carol": "carol"}
    def user(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "omnigate_app_session": return self.COOKIES.get(v)
    def authed(self): return self.user() is not None
    def csrf_ok(self): return not self.headers.get("Cookie") or bool(self.headers.get("X-Requested-With"))
    def do_GET(self):
        p = self.path
        if p == "/app/public-config": return self._j(200, {"llmConfigured": True})
        if p == "/app/auth-config": return self._j(200, {"ssoEnabled": Fake.sso, "ssoLabel": "Okta"})
        if p == "/app/oidc/login":
            Fake.sso_hosts.append((self.headers.get("Host"), self.headers.get("X-Forwarded-Proto")))
            return self._j(302, {}, [("Location", "https://idp.example/authorize?client_id=x&state=S1&nonce=N"), ("Set-Cookie", "omnigate_app_oidc_state=ST; Path=/; HttpOnly; SameSite=Lax")])
        if p.startswith("/app/oidc/callback?"):
            q = dict(x.split("=", 1) for x in p.split("?", 1)[1].split("&")); Fake.sso_hosts.append((self.headers.get("Host"), self.headers.get("Cookie")))
            if q.get("state") != "S1" or "omnigate_app_oidc_state=ST" not in (self.headers.get("Cookie") or "") or q.get("code") == "bad": return self._j(302, {}, [("Location", "/login?sso=failed")])
            if q.get("code") == "nobody": return self._j(302, {}, [("Location", "/login?sso=unknown")])
            return self._j(302, {}, [("Location", "/"), ("Set-Cookie", "omnigate_app_session=srv-cookie; Path=/; HttpOnly; SameSite=Lax")])
        if not self.authed(): return self._j(401, {"error": "not logged in"})
        if p == "/app/whoami": return self._j(200, dict({"username": self.user(), "canSeeSql": True, "canUploadFiles": Fake.can_upload}, **({"edition": Fake.edition, "features": {"workflows": not Fake.wf_off}} if Fake.edition else {})))
        if p == "/app/namespaces": return self._j(200, {"success": True, "namespaces": Fake.user_ns.get(self.user(), Fake.namespaces)})
        if p.startswith("/app/agents/"):
            if Fake.agents_off: return self._j(404, {})
            if p == "/app/agents/cases": return self._j(200, {"cases": Fake.agent_cases})
            if p.startswith("/app/agents/cases/view?id="):
                return self._j(200, Fake.agent_view) if p.endswith("=" + Fake.agent_view["case"]["id"]) else self._j(404, {"success": False, "error": "no such case", "code": "not_found"})
            if p == "/app/agents/swarms": return self._j(200, {"swarms": Fake.agent_swarms})
            if p.startswith("/app/agents/cases/stream?id="):
                if p.endswith("=nope"): return self._j(404, {"success": False, "error": "no such case", "code": "not_found"})
                self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
                for v in (3, 4):
                    self.wfile.write(b": keep-alive\n\nevent: case\ndata: " + json.dumps({"version": v, "case": {"id": "case-1"}, "secret": "not for the page"}).encode() + b"\n\n"); self.wfile.flush()
                return
            if p == "/app/agents/audit/key": return self._j(200, {"alg": "Ed25519", "keyId": "k1", "publicKey": "PK"})
            if p.startswith("/app/agents/cases/export?id="): return self._j(200, {"format": "signed-v1", "payload": "{\"a\": 1}", "signature": {"value": "SIG"}})
        if p.startswith("/app/starter-questions"):
            Fake.starter_calls += 1; gone = Fake.starters_need_default and Fake.ns_posts and Fake.ns_posts[-1] is not None        # app 0.10.21: nothing once a Workspace is selected
            return self._j(200, {"success": True, "packs": Fake.packs, "items": [] if gone else [{"question": "q?", "origin": "approved"}], "asked": p})
        if p == "/app/conversations": return self._j(200, {"conversations": [{"id": "c1", "title": "T", "updatedAtMillis": 1}]})
        if p.startswith("/app/conversations/get"): return self._j(200, {"success": True, "id": "c1", "turns": [], "asked": p})
        if p.startswith("/app/workflows/") and Fake.wf_off: return self._j(404, {})
        if p == "/app/workflows/definitions": return self._j(200, {"definitions": [{"id": "payment-exception", "title": "Payment exception", "keyField": "payment_id", "requiredApprovals": 2}]})
        if p == "/app/workflows/queue": return self._j(200, {"runs": [{"id": "run-1", "stage": "awaiting_approval"}], "count": 1})
        if p == "/app/workflows/runs/run-1": return self._j(200, {"run": {"id": "run-1", "stage": "awaiting_approval", "payloadHash": "ab" * 32, "you": {"canApprove": True, "reason": None}}})
        if p.startswith("/app/workflows/runs/") and p.endswith("/decisions") and Fake.decisions_route:
            rid = p.split("/")[4]
            if rid != "run-1": return self._j(404, {"success": False, "error": "No such run", "code": "unknown_run"})
            return self._j(200, Fake.decisions_body)
        if p.startswith("/app/workflows/runs/") and p.endswith("/decisions"): return self._j(404, {})           # an older Server: no such route
        if p.startswith("/app/workflows/runs/"): return self._j(404, {"success": False, "error": "No such run", "code": "unknown_run"})
        return self._j(404, {})
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0); b = json.loads(self.rfile.read(n) or b"{}")
        if self.path == "/app/login":
            ck = {"alice": "srv-cookie", "bob": "srv-bob", "carol": "srv-carol"}.get(b.get("username"))
            if ck and b.get("password") == "pw": return self._j(200, {"success": True}, [("Set-Cookie", "omnigate_app_session=%s; Path=/; HttpOnly" % ck)])
            return self._j(200, {"success": False, "error": "bad credentials"})
        if not self.csrf_ok(): return self._j(403, {"error": "cross-site request refused"})
        if not self.authed(): return self._j(401, {})
        if self.path == "/app/logout": return self._j(200, {"success": True})
        if self.path.startswith("/app/agents/proposal/"):
            Fake.prop_posts.append((self.path, b, self.user()))
            if Fake.wf_refuse: st, code, extra = Fake.wf_refuse; return self._j(st, dict({"success": False, "error": "refused: " + code, "code": code}, **extra))
            return self._j(200, {"success": True, "proposal": {"id": b.get("id"), "status": "pending"}})
        if self.path.startswith("/app/workflows/"):
            if Fake.wf_off: return self._j(404, {})
            Fake.wf_posts.append((self.path, b, self.user()))
            if Fake.wf_refuse: st, code, extra = Fake.wf_refuse; return self._j(st, dict({"success": False, "error": "refused: " + code, "code": code}, **extra))
            return self._j(201 if self.path.endswith("/start") else 200, {"created": True, "run": {"id": "run-1", "stage": "facts"}})
        if self.path == "/api/ask/cancel":
            Fake.cancels.append((b.get("queryId"), self.user())); return self._j(200, {"success": True, "cancelled": b.get("queryId") == "11111111-2222-3333-4444-555555555555"})
        if self.path in ("/app/feedback", "/app/help-request", "/app/questions/save-as-reusable"):
            Fake.simple_posts.append((self.path, b, self.user()))
            if Fake.simple_refuse: return self._j(200, {"success": False, "error": Fake.simple_refuse})
            return self._j(200, {"success": True, "alreadySaved": False} if "reusable" in self.path else {"success": True})
        if self.path == "/app/uploads":
            Fake.server_uploads.append((b, self.user()))
            if Fake.upload_refuse: return self._j(403, {"success": False, "error": Fake.upload_refuse})
            return self._j(200, {"success": True, "uploadId": "su1", "conversationId": "conv-u", "filename": b["filename"], "rowCount": 3, "truncated": False})
        if self.path == "/app/session/namespace": Fake.ns_posts.append(b["namespaceId"]); return self._j(200, {"success": True})
        if self.path == "/api/ask":
            if Fake.ask_status != 200: return self._j(Fake.ask_status, {})
            Fake.ask_posts.append(b); self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
            for e in ({"step": "understanding", "conversationId": "c1"}, {"step": "sql", "sql": "SELECT 1", "model": "m"}, {"step": "planned", "backends": ["pg"], "source": "question_bank"},
                      {"step": "check", "id": "write_safety", "status": "pass"}, {"step": "done", "answer": "one", "columns": ["x"], "rows": [["1"]], "sql": "SELECT 1", "conversationId": "c1"}):
                self.wfile.write(b"data: " + json.dumps(e).encode() + b"\n\n"); self.wfile.flush()
            return
        self._j(404, {})

class FakeAdapter(BaseHTTPRequestHandler):
    ingests = []; fail = None; gps = False; kind = "audio"; ext = ".wav"
    def log_message(self, *a): pass
    def _j(self, code, o):
        b = json.dumps(o).encode(); self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path == "/adapter": return self._j(200, {"id": "fake-audio", "title": "Fake", "kind": FakeAdapter.kind, "accepts": {"extensions": [FakeAdapter.ext] + ([".tsv"] if FakeAdapter.kind == "table" else []), "mime": ["audio/wav"]}, "maxBytes": 1000, "nonCommercial": FakeAdapter.kind == "audio"})
        self._j(404, {})
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)); FakeAdapter.ingests.append((self.headers.get("X-Filename"), len(body)))
        if FakeAdapter.fail: return self._j(FakeAdapter.fail, {"error": "bad audio"})
        self._j(200, {"result": {"top": "Cardinalis cardinalis", **({"gps": {"lat": 1, "lon": 2}} if FakeAdapter.gps else {})}, "notes": ["n"] + (["The file carries a GPS location (1, 2)."] if FakeAdapter.gps else []), "licence": "NC", "askPrompts": ["How many recordings of Cardinalis cardinalis?"]})

def serve(handler):
    s = ThreadingHTTPServer(("127.0.0.1", 0), handler); threading.Thread(target=s.serve_forever, daemon=True).start(); return s

class Client:
    def __init__(self, port): self.port, self.cookie = port, None
    def call(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10); h = dict(headers or {})
        if method in ("POST", "DELETE"): h.setdefault("X-Requested-With", "test")
        if self.cookie: h["Cookie"] = self.cookie
        if body is not None: h["Content-Type"] = "application/json"
        if isinstance(body, bytes): h["Content-Type"] = (headers or {}).get("Content-Type", "audio/wav")
        c.request(method, path, body if isinstance(body, bytes) else (json.dumps(body) if body is not None else None), h); r = c.getresponse(); raw = r.read().decode()
        sc = r.getheader("Set-Cookie")
        if sc and sc.startswith("abba_session=") and "Max-Age=0" not in sc: self.cookie = sc.split(";")[0]
        return r.status, raw, r

class LayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fake = serve(FakeServer); cls.adapter = serve(FakeAdapter); cls.layer = serve(app.H); app.SERVER = Upstream("http://127.0.0.1:%d" % cls.fake.server_port)
    @classmethod
    def tearDownClass(cls): cls.fake.shutdown(); cls.adapter.shutdown(); cls.layer.shutdown()
    def setUp(self):
        Fake.namespaces = [{"id": "treasury", "name": "Treasury"}]; Fake.packs = [{"id": "bom"}]; Fake.ask_posts = []; Fake.ns_posts = []; Fake.ask_status = 200
        Fake.can_upload = True; Fake.user_ns = {}; Fake.wf_off = False; Fake.wf_refuse = None; Fake.wf_posts = []; Fake.decisions_route = False; Fake.edition = None; Fake.starters_need_default = False; Fake.starter_calls = 0; os.environ.pop("ABBA_UPLOAD_SHARING", None); os.environ.pop("ABBA_UPLOAD_ADMINS", None); FakeAdapter.ingests = []; FakeAdapter.fail = None
        app.ADAPTERS = adapters.Registry("http://127.0.0.1:%d" % self.adapter.server_port); app.UPLOADS = uploads.Store(1.0)
        Fake.prop_posts = []; Fake.agents_off = False; Fake.agent_cases = []; Fake.agent_view = {}; Fake.agent_swarms = []; os.environ.pop("ABBA_JUDGE_URL", None)
        Fake.sso = True; Fake.sso_hosts = []; app.PUBLIC = ""; app.SSO_PENDING.clear()
        app.SESSIONS.clear(); os.environ.pop("ABBA_SCOPE_HINT", None); os.environ.pop("ABBA_DECISION_FILE", None)
        self.c = Client(self.layer.server_port)
    def signin(self):
        s, raw, r = self.c.call("POST", "/login", {"username": "alice", "password": "pw"}); self.assertEqual(s, 200, raw); return r
    def J(self, raw): return json.loads(raw)

    def sso_get(self, path, cookie=None):
        c = http.client.HTTPConnection("127.0.0.1", self.layer.server_port, timeout=10); c.request("GET", path, headers={"Cookie": cookie} if cookie else {})
        r = c.getresponse(); r.read(); return r.status, r.getheader("Location"), r.headers.get_all("Set-Cookie") or []

    def test_single_sign_on_is_relayed_and_the_server_cookie_stays_in_the_layer(self):
        s, raw, _ = self.c.call("GET", "/sso/config"); self.assertEqual(self.J(raw), {"enabled": False})              # no public address: off
        s, _, _ = self.sso_get("/sso/login"); self.assertEqual(s, 404)
        app.PUBLIC = "https://abba.example:8443"
        s, raw, _ = self.c.call("GET", "/sso/config"); self.assertEqual(self.J(raw), {"enabled": True, "label": "Okta"})
        s, where, cookies = self.sso_get("/sso/login"); self.assertEqual((s, where.split("?")[0]), (302, "https://idp.example/authorize"))
        self.assertEqual(Fake.sso_hosts[0], ("abba.example:8443", "https"))                                          # the provider will come back to the layer, not the Server
        bind = cookies[0].split(";")[0]; self.assertTrue(bind.startswith("abba_sso=")); self.assertIn("SameSite=Lax", cookies[0]); self.assertNotIn("omnigate", cookies[0])
        s, where, _ = self.sso_get("/app/oidc/callback?state=S1&code=abc"); self.assertEqual((s, where), (302, "/?sso=failed"))      # another browser: no binding cookie
        s, where, cookies = self.sso_get("/app/oidc/callback?state=S1&code=abc", bind); self.assertEqual((s, where), (302, "/"))
        mine = [c for c in cookies if c.startswith("abba_session=")][0]; self.assertIn("SameSite=Strict", mine); self.assertNotIn("srv-cookie", " ".join(cookies))
        self.c.cookie = mine.split(";")[0]; s, raw, _ = self.c.call("GET", "/whoami"); self.assertEqual((s, self.J(raw)["layerUser"]), (200, "alice"))
        s, where, _ = self.sso_get("/app/oidc/callback?state=S1&code=abc", bind); self.assertEqual(where, "/?sso=failed")           # a binding works once

    def test_single_sign_on_refusals_are_reported_not_hidden(self):
        app.PUBLIC = "http://abba.example"
        for code, want in (("nobody", "/?sso=unknown"), ("bad", "/?sso=failed")):
            s, where, cookies = self.sso_get("/sso/login"); bind = cookies[0].split(";")[0]
            s, where, cookies = self.sso_get("/app/oidc/callback?state=S1&code=" + code, bind); self.assertEqual(where, want); self.assertFalse([c for c in cookies if c.startswith("abba_session=")])
        s, where, cookies = self.sso_get("/sso/login"); bind = cookies[0].split(";")[0]
        s, where, _ = self.sso_get("/app/oidc/callback?state=OTHER&code=abc", bind); self.assertEqual(where, "/?sso=failed")        # a state that is not the one we began with
        Fake.sso = False; s, raw, _ = self.c.call("GET", "/sso/config"); self.assertEqual(self.J(raw), {"enabled": False})

    def test_manage_link_is_shown_only_when_configured_and_to_listed_users(self):
        self.signin()
        try:
            s, raw, _ = self.c.call("GET", "/status"); self.assertNotIn("adminUrl", self.J(raw))
            os.environ["ABBA_ADMIN_URL"] = "javascript:alert(1)"; s, raw, _ = self.c.call("GET", "/status"); self.assertNotIn("adminUrl", self.J(raw))
            os.environ["ABBA_ADMIN_URL"] = "https://admin.example/admin"; s, raw, _ = self.c.call("GET", "/status"); self.assertEqual(self.J(raw)["adminUrl"], "https://admin.example/admin")
            os.environ["ABBA_ADMIN_USERS"] = "curator, bob"; s, raw, _ = self.c.call("GET", "/status"); self.assertNotIn("adminUrl", self.J(raw))          # alice is not listed
            os.environ["ABBA_ADMIN_USERS"] = "alice"; s, raw, _ = self.c.call("GET", "/status"); self.assertIn("adminUrl", self.J(raw))
        finally: os.environ.pop("ABBA_ADMIN_URL", None); os.environ.pop("ABBA_ADMIN_USERS", None)

    def test_the_audit_view_is_off_unless_configured_and_limited_to_the_listed_auditors(self):
        import audit as A
        d = tempfile.TemporaryDirectory(); path = os.path.join(d.name, "decisions.jsonl")
        prev, lines = "genesis", []
        for b in ({"decision_id": "assess-3", "definition": "risk-assessment", "started_at": "2026-11-21T09:00:00+00:00", "outcome": "record approved by bob: live", "approvals": [{"approver": "bob", "at": "2026-11-21T10:00:00+00:00"}], "facts": {"secret": "estate row"}},
                  {"decision_id": "rca-1", "definition": "incident-cluster-rca", "started_at": "2026-11-20T09:00:00+00:00", "outcome": "declined by carol", "approvals": [], "rejection": {"approver": "carol", "reason": "Sent back: x", "at": "2026-11-20T11:00:00+00:00"}}):
            h = A.entry_hash(prev, b); lines.append({"prev": prev, "body": b, "hash": h}); prev = h
        with open(path, "w") as f: f.write("".join(json.dumps(l) + "\n" for l in lines))
        self.signin()
        try:
            s, raw, _ = self.c.call("GET", "/status"); self.assertEqual(self.J(raw)["audit"], {"enabled": False, "allowed": False})
            s, raw, _ = self.c.call("GET", "/audit/records"); self.assertEqual((s, self.J(raw)["error"]["code"]), (404, "audit_off"))
            os.environ["ABBA_AUDIT_FILE"] = path
            s, raw, _ = self.c.call("GET", "/status"); self.assertEqual(self.J(raw)["audit"], {"enabled": True, "allowed": False})               # nobody is listed: nobody may read it
            s, raw, _ = self.c.call("GET", "/audit/records"); self.assertEqual((s, self.J(raw)["error"]["code"]), (403, "not_an_auditor"))
            s, raw, _ = self.c.call("GET", "/audit/export"); self.assertEqual(s, 403)
            os.environ["ABBA_AUDIT_USERS"] = "bob"; s, raw, _ = self.c.call("GET", "/audit/records"); self.assertEqual(s, 403)                       # alice is not listed
            os.environ["ABBA_AUDIT_USERS"] = "alice, bob"
            s, raw, _ = self.c.call("GET", "/status"); self.assertEqual(self.J(raw)["audit"], {"enabled": True, "allowed": True})
            s, raw, _ = self.c.call("GET", "/audit/records"); v = self.J(raw); self.assertEqual((s, v["chainValid"], v["total"], len(v["rows"])), (200, True, 2, 2)); self.assertNotIn("estate row", raw)
            s, raw, _ = self.c.call("GET", "/audit/records?outcome=declined&actor=carol"); self.assertEqual([r["runId"] for r in self.J(raw)["rows"]], ["rca-1"])
            s, raw, _ = self.c.call("GET", "/audit/records?outcome=maybe"); self.assertEqual(s, 400)
            s, raw, _ = self.c.call("GET", "/audit/records?since=yesterday"); self.assertEqual(s, 400)
            s, raw, r = self.c.call("GET", "/audit/export?definition=risk-assessment")
            self.assertEqual(s, 200); self.assertIn("attachment", r.getheader("Content-Disposition")); hdr = json.loads(raw.splitlines()[0]); self.assertIsNone(hdr["signature"]); self.assertEqual(hdr["entries"], 1); self.assertIn("estate row", raw)
            os.rename(path, path + ".gone")                                                             # a file that does not exist is its own state, neither damaged nor an all-clear
            s, raw, _ = self.c.call("GET", "/audit/records"); v = self.J(raw); self.assertEqual((s, v["missing"], v["chainValid"], v["total"]), (200, True, None, 0))
            s, raw, _ = self.c.call("GET", "/audit/export"); self.assertEqual((s, self.J(raw)["error"]["code"]), (404, "no_record_yet"))
            os.rename(path + ".gone", path)
            with open(path, "a") as f: f.write("not json\n")                                            # a damaged file is an error, not a silent empty answer
            s, raw, _ = self.c.call("GET", "/audit/records"); self.assertEqual((s, self.J(raw)["error"]["code"]), (502, "audit_unreadable"))
        finally: os.environ.pop("ABBA_AUDIT_FILE", None); os.environ.pop("ABBA_AUDIT_USERS", None); d.cleanup()
    def test_read_only_tour_holds_no_passwords_and_cannot_sign_anyone_in(self):
        os.environ["ABBA_DEMO_TOUR"] = "readonly"; os.environ["ABBA_DEMO_PERSONAS"] = "alice:pw"
        try:
            s, raw, _ = self.c.call("GET", "/tour"); d = self.J(raw); self.assertEqual((d["enabled"], d["readOnly"], d["personas"]), (True, True, [])); self.assertNotIn("pw", raw)
            s, raw, _ = self.c.call("GET", "/status"); t = self.J(raw)["tour"]; self.assertEqual((t["enabled"], t["readOnly"]), (True, True))
            s, raw, _ = self.c.call("POST", "/tour/signin", {"persona": "alice"}); self.assertEqual((s, self.J(raw)["error"]["code"]), (404, "not_found"))
        finally:
            os.environ.pop("ABBA_DEMO_TOUR", None); os.environ.pop("ABBA_DEMO_PERSONAS", None)

    def test_demo_tour_is_off_by_default_and_signs_in_named_people_without_exposing_passwords(self):
        os.environ.pop("ABBA_DEMO_TOUR", None); os.environ.pop("ABBA_DEMO_PERSONAS", None)
        s, raw, _ = self.c.call("GET", "/tour"); self.assertEqual((s, self.J(raw)["enabled"]), (200, False))
        s, raw, _ = self.c.call("POST", "/tour/signin", {"persona": "alice"}); self.assertEqual((s, self.J(raw)["error"]["code"]), (404, "not_found"))
        os.environ["ABBA_DEMO_TOUR"] = "on"; os.environ["ABBA_DEMO_PERSONAS"] = "alice:pw,bob:pw"
        try:
            s, raw, _ = self.c.call("GET", "/tour"); d = self.J(raw); self.assertEqual((d["enabled"], d["personas"]), (True, ["alice", "bob"])); self.assertNotIn("pw", raw)
            s, raw, _ = self.c.call("GET", "/status"); self.assertTrue(self.J(raw)["tour"]["enabled"])
            s, raw, _ = self.c.call("POST", "/tour/signin", {"persona": "mallory"}); self.assertEqual((s, self.J(raw)["error"]["code"]), (400, "unknown_persona"))
            self.signin(); first = self.c.cookie
            s, raw, _ = self.c.call("POST", "/tour/signin", {"persona": "bob"}); self.assertEqual((s, self.J(raw)["username"]), (200, "bob")); self.assertNotEqual(self.c.cookie, first)
            self.assertEqual(len(app.SESSIONS), 1)                                  # the old session ended once the new one existed
        finally: os.environ.pop("ABBA_DEMO_TOUR", None); os.environ.pop("ABBA_DEMO_PERSONAS", None)
    def test_cancel_relays_the_query_id_to_the_server_as_the_signed_in_user_and_refuses_a_bad_id(self):
        self.signin(); Fake.cancels.clear()
        s, raw, _ = self.c.call("POST", "/cancel", {"queryId": "11111111-2222-3333-4444-555555555555"}); self.assertEqual((s, self.J(raw)), (200, {"success": True, "cancelled": True}))
        self.assertEqual(Fake.cancels, [("11111111-2222-3333-4444-555555555555", "alice")])
        s, raw, _ = self.c.call("POST", "/cancel", {"queryId": "99999999-0000-0000-0000-000000000000"}); self.assertEqual(self.J(raw)["cancelled"], False)          # nothing running under that id: not an error
        for bad in ({}, {"queryId": ""}, {"queryId": "../../x"}, {"queryId": "a b"}, {"queryId": "x" * 200}):
            s, raw, _ = self.c.call("POST", "/cancel", bad); self.assertEqual(s, 400, bad)
        self.assertEqual(len(Fake.cancels), 2)                                                                                                         # a refused id never reached the Server
        self.c.cookie = None; s, raw, _ = self.c.call("POST", "/cancel", {"queryId": "11111111-2222-3333-4444-555555555555"}); self.assertEqual(s, 401)
    def test_the_audit_record_is_not_an_mcp_tool(self):
        self.assertFalse([t["name"] for t in tools.tool_list() if "audit" in t["name"] or "export" in t["name"]])

    def test_tools_are_generated_from_the_contract_and_never_include_approval(self):
        names = [t["name"] for t in tools.tool_list()]
        self.assertEqual(names, ["list_packs", "ask", "get_decisions", "status", "list_adapters", "list_uploads", "list_workflow_definitions", "list_workflows", "get_workflow_run"])
        self.assertFalse([n for n in names if "approve" in n or "reject" in n])
        s, raw, _ = self.c.call("GET", "/tools"); self.assertEqual([t["name"] for t in self.J(raw)["tools"]], names)

    def test_packs_without_sign_in_have_unknown_load_state(self):
        s, raw, _ = self.c.call("GET", "/packs"); d = self.J(raw)
        self.assertEqual(s, 200); self.assertEqual(len(d["packs"]), 7); self.assertTrue(all(p["loaded"] is None for p in d["packs"]))

    def test_bad_login_is_refused_and_good_login_hides_the_server_cookie(self):
        s, raw, _ = self.c.call("POST", "/login", {"username": "alice", "password": "no"}); self.assertEqual(s, 401)
        r = self.signin(); sc = r.getheader("Set-Cookie")
        self.assertIn("HttpOnly", sc); self.assertIn("SameSite=Strict", sc); self.assertNotIn("srv-cookie", sc)

    def test_packs_show_workspace_category_and_unknown(self):
        self.signin(); d = {p["id"]: p["loaded"] for p in self.J(self.c.call("GET", "/packs")[1])["packs"]}
        self.assertEqual((d["treasury"], d["bom"], d["it-risk"]), ("workspace", "category", None))

    def test_ask_in_a_pack_with_a_workspace(self):
        self.signin(); s, raw, _ = self.c.call("POST", "/ask", {"question": "cash?", "workspaceId": "treasury"}); d = self.J(raw)
        self.assertEqual(s, 200, raw); self.assertEqual(Fake.ns_posts, ["treasury"]); self.assertEqual(d["answer"], "one")
        e = d["evidence"]; self.assertEqual((e["workspace"], e["pack"], e["scopeEnforcedBy"], e["origin"]), ("treasury", "treasury", "server-backends", "question_bank"))
        self.assertEqual(e["sources"], [{"id": "pg"}]); self.assertEqual(e["sql"], "SELECT 1"); self.assertEqual(e["checks"], [{"id": "write_safety", "status": "pass"}])
        self.assertTrue(any("schemas" in w for w in e["warnings"]))
        self.assertEqual(Fake.ask_posts[0]["question"], "cash?")

    def test_the_workspace_is_only_set_when_it_changes(self):
        self.signin()
        for _ in range(2): self.c.call("POST", "/ask", {"question": "q", "workspaceId": "treasury"})
        self.c.call("POST", "/ask", {"question": "q"})
        self.assertEqual(Fake.ns_posts, ["treasury", None])

    def test_all_data_and_a_pack_without_a_workspace(self):
        self.signin(); e = self.J(self.c.call("POST", "/ask", {"question": "q"})[1])["evidence"]; self.assertEqual((e["workspace"], e["scopeEnforcedBy"]), ("all", "none"))
        e = self.J(self.c.call("POST", "/ask", {"question": "q", "workspaceId": "bom"})[1])["evidence"]
        self.assertEqual(e["scopeEnforcedBy"], "none"); self.assertTrue(any("No Workspace is configured" in w for w in e["warnings"])); self.assertEqual(Fake.ask_posts[-1]["question"], "q")

    def test_scope_hint_is_opt_in_and_says_so(self):
        os.environ["ABBA_SCOPE_HINT"] = "on"; self.signin()
        e = self.J(self.c.call("POST", "/ask", {"question": "q", "workspaceId": "bom"})[1])["evidence"]
        self.assertEqual(e["scopeEnforcedBy"], "abba-hint"); self.assertIn("pg.bom", Fake.ask_posts[-1]["question"])

    def test_a_cookie_post_without_the_csrf_header_is_refused(self):
        self.signin(); s, raw, _ = self.c.call("POST", "/ask", {"question": "q"}, {"X-Requested-With": ""})
        self.assertEqual((s, self.J(raw)["error"]["code"]), (403, "cross_site_refused"))

    def test_ask_input_errors(self):
        s, raw, _ = self.c.call("POST", "/ask", {"question": "q"}); self.assertEqual(s, 401)
        self.signin()
        self.assertEqual(self.c.call("POST", "/ask", {"question": " "})[0], 400)
        self.assertEqual(self.c.call("POST", "/ask", {"question": "q", "workspaceId": "nope"})[0], 404)
        self.assertEqual(self.c.call("POST", "/ask", {"question": "x" * 4001})[0], 400)

    def test_streaming_relays_events_and_puts_evidence_before_done(self):
        self.signin(); s, raw, _ = self.c.call("POST", "/ask", {"question": "q", "workspaceId": "treasury"}, {"Accept": "text/event-stream"})
        steps = [json.loads(l[6:])["step"] for l in raw.split("\n") if l.startswith("data: ")]
        self.assertEqual(steps, ["understanding", "sql", "planned", "check", "evidence", "done"])

    def test_a_server_401_ends_the_layer_session(self):
        self.signin(); Fake.ask_status = 401
        s, raw, _ = self.c.call("POST", "/ask", {"question": "q"}); self.assertEqual((s, self.J(raw)["error"]["code"]), (401, "server_session_ended"))
        self.assertEqual(self.c.call("GET", "/whoami")[0], 401)

    def test_status_reports_workflows_unavailable_on_the_free_edition(self):
        Fake.wf_off = True; self.signin(); d = self.J(self.c.call("GET", "/status")[1])
        self.assertTrue(d["server"]["reachable"]); self.assertFalse(d["workflows"]["available"]); self.assertIn("404", d["workflows"]["note"])

    def _decision_file(self, tamper=False):
        es, prev = [], ""
        for i, (run, typ) in enumerate([("run-1", "started"), ("run-2", "started"), ("run-1", "approved")], 1):
            e = {"seq": i, "prevHash": prev, "ts": "2026-11-17T00:00:0%dZ" % i, "runId": run, "type": typ, "actor": "alice", "details": {"b": "2", "a": "1"}}
            e["hash"] = decisions.entry_hash(e); prev = e["hash"]; es.append(e)
        if tamper: es[1]["details"]["a"] = "x"
        f = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False); f.write("\n".join(json.dumps(e) for e in es)); f.close(); return f.name

    def test_decisions(self):
        self.signin(); self.assertEqual(self.c.call("GET", "/decisions?runId=run-1")[0], 501)
        os.environ["ABBA_DECISION_FILE"] = self._decision_file()
        d = self.J(self.c.call("GET", "/decisions?runId=run-1")[1]); self.assertTrue(d["chainValid"]); self.assertEqual([e["seq"] for e in d["entries"]], [1, 3]); self.assertEqual(d["totalEntries"], 3)
        self.assertEqual(self.c.call("GET", "/decisions?runId=run-9")[0], 404)       # the Server does not show this user that run
        self.assertEqual(self.c.call("GET", "/decisions")[0], 400)
        os.environ["ABBA_DECISION_FILE"] = self._decision_file(tamper=True)
        d = self.J(self.c.call("GET", "/decisions?runId=run-1")[1]); self.assertFalse(d["chainValid"]); self.assertEqual(d["firstBadSeq"], 2)

    def _server_entries(self, tamper=False):
        es = []; prev = ""
        for i, typ in enumerate(("start", "recommendation", "approval"), 1):
            e = {"seq": i * 2, "ts": "2026-11-18T00:00:0%dZ" % i, "runId": "run-1", "type": typ, "actor": "alice", "details": {"b": "2", "a": "1"}, "prevHash": prev}
            e["hash"] = decisions.entry_hash(e); prev = e["hash"]; es.append(e)
        if tamper: es[1]["details"]["a"] = "edited"
        Fake.decisions_body = {"runId": "run-1", "entries": es, "count": len(es), "chainValid": True, "chainBrokenAtSeq": None}

    def agents_case(self):
        import test_cases as TC
        Fake.agent_cases = [{"id": "case-1", "owner": "alice", "title": "Six outages", "status": "open", "keys": ["id:nov-2026-cluster"], "openedAt": 1, "updatedAt": 5, "entries": 3, "agents": ["IT risk watcher"], "waiting": 0}]
        Fake.agent_view = TC.view(TC.WATCHED); Fake.agent_swarms = [TC.SWARM]

    def test_the_cases_list_is_the_servers_cases_with_the_stage_each_has_reached(self):
        self.agents_case(); self.signin()
        s, raw, _ = self.c.call("GET", "/cases"); self.assertEqual(s, 200, raw)
        c = self.J(raw)["cases"]; self.assertEqual((c[0]["id"], c[0]["stage"], c[0]["entries"]), ("case-1", "working", 3))

    def test_a_case_is_composed_from_the_case_the_swarm_and_our_check_and_a_missing_check_is_never_a_pass(self):
        self.agents_case(); self.signin()
        s, raw, _ = self.c.call("GET", "/cases/case-1"); self.assertEqual(s, 200, raw)
        d = self.J(raw); st = {x["id"]: x for x in d["steps"]}
        self.assertEqual((st["watch"]["state"], st["investigate"]["state"]), ("handed_over", "working"))
        self.assertEqual(d["case_ids"], ["nov-2026-cluster"]); self.assertEqual(d["swarm"]["id"], "swarm-1")
        self.assertEqual(d["checks"]["judge"]["available"], False)                      # no check configured: advice that says so
        self.assertEqual(st["judge"]["state"], "waiting")

    def test_the_case_page_asks_our_check_for_the_incident_case_and_shows_its_block(self):
        self.agents_case(); self.signin(); seen = []
        class J(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_GET(self):
                seen.append((self.path, self.headers.get("Authorization"))); b = json.dumps({"known": True, "verdict": "block", "reasons": ["NSANet"], "checks": [{"rule": "grades_match_the_evidence", "ok": False, "detail": "x"}]}).encode()
                self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        srv = serve(J); os.environ["ABBA_JUDGE_URL"] = "http://127.0.0.1:%d" % srv.server_port; os.environ["ABBA_JUDGE_TOKEN"] = "tok"
        try:
            d = self.J(self.c.call("GET", "/cases/case-1")[1])
            self.assertEqual(seen, [("/check?case=nov-2026-cluster", "Bearer tok")]); self.assertEqual((d["checks"]["judge"]["available"], d["checks"]["judge"]["verdict"]), (True, "block"))
        finally: srv.shutdown(); os.environ.pop("ABBA_JUDGE_TOKEN", None)

    def test_a_proposal_decision_sends_only_the_whitelisted_fields_as_the_signed_in_person(self):
        self.signin()
        H = "ab" * 32
        for action, sent, want in (("approve", {"payloadHash": H, "note": " ok ", "user": "mallory", "owner": "x"}, {"id": "p-1", "payloadHash": H, "note": "ok"}),
                                   ("reject", {"reason": "no", "user": "m"}, {"id": "p-1", "reason": "no"}), ("hold", {"reason": "wait"}, {"id": "p-1", "reason": "wait"}),
                                   ("release", {"note": "clear"}, {"id": "p-1", "note": "clear"}), ("send-back", {"reason": "fix"}, {"id": "p-1", "reason": "fix"}),
                                   ("require-approvals", {"requiredApprovals": 2, "reason": "rating", "user": "m"}, {"id": "p-1", "requiredApprovals": 2, "reason": "rating"})):
            st, raw, _ = self.c.call("POST", "/proposals/p-1/" + action, sent); self.assertEqual(st, 200, raw)
            self.assertEqual(Fake.prop_posts[-1], ("/app/agents/proposal/" + action, want, "alice"))

    def test_a_proposal_decision_is_checked_before_it_is_sent_and_the_servers_refusal_keeps_its_code(self):
        self.signin(); n = len(Fake.prop_posts)
        for path, body in (("/proposals/p-1/approve", {}), ("/proposals/p-1/approve", {"payloadHash": "zz"}), ("/proposals/p-1/reject", {}), ("/proposals/p-1/hold", {"reason": "  "}),
                           ("/proposals/p-1/require-approvals", {"requiredApprovals": 1}), ("/proposals/p-1/require-approvals", {"requiredApprovals": True}), ("/proposals/p-1/send-back", {"reason": "x" * 1001})):
            st, raw, _ = self.c.call("POST", path, body); self.assertEqual(st, 400, (path, body, raw))
        for path in ("/proposals/p-1/delete", "/proposals/../approve"):
            st, _, _ = self.c.call("POST", path, {"reason": "x"}); self.assertEqual(st, 404, path)
        self.assertEqual(len(Fake.prop_posts), n)
        Fake.wf_refuse = (409, "blocked", {}); st, raw, _ = self.c.call("POST", "/proposals/p-1/approve", {"payloadHash": "ab" * 32}); self.assertEqual(st, 409)
        self.assertEqual(json.loads(raw)["error"]["code"] if isinstance(json.loads(raw).get("error"), dict) else json.loads(raw).get("code"), "blocked")

    def test_the_case_stream_passes_only_the_fact_that_it_changed(self):
        self.signin()
        st, raw, _ = self.c.call("GET", "/cases/case-1/stream")
        frames = [json.loads(l[6:]) for l in raw.split("\n") if l.startswith("data: ")]
        self.assertEqual((st, frames), (200, [{"event": "changed", "version": 3}, {"event": "changed", "version": 4}]))
        self.assertNotIn("not for the page", raw)
        st, _, _ = self.c.call("GET", "/cases/nope/stream"); self.assertEqual(st, 404)

    def test_the_signed_export_and_the_audit_key_pass_through_untouched(self):
        self.signin()
        st, raw, _ = self.c.call("GET", "/cases/case-1/export"); self.assertEqual(st, 200); self.assertEqual(json.loads(raw)["payload"], '{"a": 1}')
        st, raw, _ = self.c.call("GET", "/audit-key"); self.assertEqual(json.loads(raw)["keyId"], "k1")
        st, _, _ = self.c.call("GET", "/cases/bad%20id/export"); self.assertEqual(st, 404)

    def test_cases_need_a_session_and_agents_off_and_unknown_cases_are_plain_answers(self):
        s, _, _ = self.c.call("GET", "/cases"); self.assertEqual(s, 401)
        self.agents_case(); self.signin()
        s, raw, _ = self.c.call("GET", "/cases/not-there"); self.assertEqual(s, 404)
        s, raw, _ = self.c.call("GET", "/cases/bad%20id!"); self.assertEqual(s, 404); self.assertEqual(self.J(raw)["error"]["code"], "unknown_case")
        Fake.agents_off = True
        s, raw, _ = self.c.call("GET", "/cases"); self.assertEqual((s, self.J(raw)["error"]["code"]), (404, "agents_off"))

    def test_the_decision_record_comes_from_the_server_when_it_serves_it(self):
        Fake.decisions_route = True; self._server_entries(); self.signin()
        d = self.J(self.c.call("GET", "/decisions?runId=run-1")[1])
        self.assertEqual((d["source"], d["chainValid"], d["entriesVerified"], d["count"], d["totalEntries"]), ("server", True, True, 3, None))
        self.assertEqual(self.c.call("GET", "/decisions?runId=run-9")[0], 404); self.assertEqual(self.c.call("GET", "/decisions?runId=../x")[0], 404)
        self._server_entries(tamper=True); d = self.J(self.c.call("GET", "/decisions?runId=run-1")[1])
        self.assertFalse(d["entriesVerified"]); self.assertTrue(d["chainValid"])                                # the layer recomputed the hashes itself; the chain verdict stays the Server's

    def test_an_older_server_falls_back_to_the_shared_file_and_says_so(self):
        self.signin(); os.environ["ABBA_DECISION_FILE"] = self._decision_file()
        d = self.J(self.c.call("GET", "/decisions?runId=run-1")[1]); self.assertEqual((d["source"], d["entriesVerified"], d["count"]), ("file", True, 2))
        del os.environ["ABBA_DECISION_FILE"]; s, raw, _ = self.c.call("GET", "/decisions?runId=run-1"); self.assertEqual((s, self.J(raw)["error"]["code"]), (501, "decisions_unavailable")); self.assertIn("0.10.20", self.J(raw)["error"]["message"])

    def test_status_takes_the_edition_and_workflow_availability_from_whoami_when_the_server_reports_them(self):
        Fake.edition = "commercial"; self.signin(); d = self.J(self.c.call("GET", "/status")[1])
        self.assertEqual((d["edition"], d["workflows"]["available"], d["decisions"]), ("commercial", True, {"readable": True, "via": "server"}))
        Fake.edition = "free"; Fake.wf_off = True; d = self.J(self.c.call("GET", "/status")[1]); self.assertEqual((d["edition"], d["workflows"]["available"], d["decisions"]["readable"]), ("free", False, False))
        Fake.edition = None; Fake.wf_off = False; d = self.J(self.c.call("GET", "/status")[1]); self.assertNotIn("edition", d); self.assertTrue(d["workflows"]["available"])           # an older Server: probed

    def settle(self):
        import time as _t
        for _ in range(100):
            if all(s.starters for s in app.SESSIONS.values()): return
            _t.sleep(0.02)

    def test_starters_survive_the_server_going_empty_once_a_workspace_is_selected(self):
        Fake.starters_need_default = True; self.signin(); self.settle()
        s, raw, _ = self.c.call("GET", "/starters"); self.assertEqual(len(self.J(raw)["items"]), 1)
        self.c.call("POST", "/ask", {"question": "q", "workspaceId": None}); self.c.call("POST", "/ask", {"question": "q", "workspaceId": "treasury"}); self.assertEqual(Fake.ns_posts[-1], "treasury")      # a Workspace is now selected on the Server
        for path in ("/starters", "/starters?pack=bom"):
            d = self.J(self.c.call("GET", path)[1]); self.assertEqual((len(d["items"]), d.get("cached")), (1, True), path)                    # the Server would answer nothing; the layer kept the first answer

    def test_the_kept_starters_expire_and_stale_ones_still_beat_nothing(self):
        Fake.starters_need_default = True; self.signin(); self.settle(); self.c.call("POST", "/ask", {"question": "q", "workspaceId": "treasury"})
        for sess in app.SESSIONS.values(): sess.starters = {k: (v[0] - app.STARTER_TTL - 1, v[1]) for k, v in sess.starters.items()}
        d = self.J(self.c.call("GET", "/starters")[1]); self.assertEqual((len(d["items"]), d.get("stale")), (1, True))              # expired, the Server gives nothing, so the old answer is served and marked stale
        Fake.starters_need_default = False; d = self.J(self.c.call("GET", "/starters")[1]); self.assertFalse(d.get("stale")); self.assertEqual(len(d["items"]), 1)         # a live answer replaces it

    def test_kept_starters_are_per_person_and_an_unknown_pack_is_still_refused(self):
        self.signin(); self.settle(); other = self.who("bob"); import time as _t; _t.sleep(0.2)
        for k in (self.c, other): self.assertEqual(len(self.J(k.call("GET", "/starters")[1])["items"]), 1)
        sessions = list(app.SESSIONS.values()); self.assertEqual(len(sessions), 2); self.assertIsNot(sessions[0].starters, sessions[1].starters)
        self.assertEqual(self.c.call("GET", "/starters?pack=nope")[0], 404); self.assertEqual(Client(self.layer.server_port).call("GET", "/starters")[0], 401)

    def test_starters_conversations_pass_through_and_need_sign_in(self):
        for path in ("/starters", "/conversations", "/conversations/get?id=c1", "/preferences"): self.assertEqual(self.c.call("GET", path)[0], 401, path)
        self.signin()
        d = self.J(self.c.call("GET", "/starters?pack=treasury")[1]); self.assertEqual(d["items"][0]["origin"], "approved"); self.assertIn("pack=treasury", d["asked"])
        self.assertEqual(self.c.call("GET", "/starters?pack=nope")[0], 404)                  # only catalogue ids are forwarded
        self.assertEqual(self.J(self.c.call("GET", "/conversations")[1])["conversations"][0]["id"], "c1")
        d = self.J(self.c.call("GET", "/conversations/get?id=c%2F1%26x")[1]); self.assertIn("id=c%2F1%26x", d["asked"])     # the id is encoded, not spliced into the Server path

    def test_threat_reviews_are_by_the_signed_in_person_validated_and_append_only(self):
        s, _, _ = self.c.call("GET", "/threat/reviews"); self.assertEqual(s, 401)
        self.signin(); app.THREAT = threat.Store(None)
        ok = {"id": "claim:a|b", "decision": "accepted", "digest": "0123456789abcdef"}
        s, raw, _ = self.c.call("POST", "/threat/reviews", dict(ok, by="mallory")); self.assertEqual(s, 200, raw); self.assertEqual(self.J(raw)["review"]["by"], "alice")   # the reviewer is never taken from the request
        for bad in (dict(ok, decision="approved"), dict(ok, id="bad/id"), dict(ok, digest="zz"), dict(ok, decision="rejected"), dict(ok, decision="needs_evidence", reason="  "), dict(ok, reason="x" * 501)):
            s, raw, _ = self.c.call("POST", "/threat/reviews", bad); self.assertEqual(s, 400, raw)
        self.c.call("POST", "/threat/reviews", dict(ok, decision="rejected", reason="Not our system."))
        s, raw, _ = self.c.call("GET", "/threat/reviews"); r = self.J(raw)["reviews"]["claim:a|b"]
        self.assertEqual((r["decision"], r["reviews"], r["reason"]), ("rejected", 2, "Not our system."))                        # newest wins, the earlier one is kept
        self.assertEqual(len(app.THREAT.history("claim:a|b")), 2)

    def test_preferences_are_per_user_validated_and_persisted(self):
        f = tempfile.NamedTemporaryFile(suffix=".json", delete=False); f.close(); os.unlink(f.name)
        os.environ["ABBA_PREFS_FILE"] = f.name; app.PREFS.clear(); self.addCleanup(os.environ.pop, "ABBA_PREFS_FILE", None)
        self.signin(); self.assertEqual(self.J(self.c.call("GET", "/preferences")[1]), {})
        self.assertEqual(self.J(self.c.call("POST", "/preferences", {"pack": "treasury"})[1]), {"pack": "treasury"})
        self.assertEqual(json.load(open(f.name)), {"alice": {"pack": "treasury"}})
        self.assertEqual(self.c.call("POST", "/preferences", {"theme": "x"})[0], 400)        # unknown key
        self.assertEqual(self.c.call("POST", "/preferences", {"pack": "x" * 81})[0], 400)    # too long
        self.assertEqual(self.J(self.c.call("POST", "/preferences", {"pack": None})[1]), {})
        app.PREFS.clear(); app.load_prefs(); self.assertEqual(app.PREFS["alice"], {})

    def test_all_data_uses_the_all_data_workspace_when_it_exists(self):
        self.signin(); Fake.namespaces = [{"id": "treasury"}, {"id": "all-data"}]
        d = self.J(self.c.call("POST", "/ask", {"question": "q", "workspaceId": None})[1])
        self.assertEqual(Fake.ns_posts[-1], "all-data"); self.assertEqual(d["evidence"]["workspace"], "all-data"); self.assertEqual(d["evidence"]["scopeEnforcedBy"], "none")
        Fake.namespaces = [{"id": "treasury"}]; self.c.call("POST", "/ask", {"question": "q", "workspaceId": None}); self.assertIsNone(Fake.ns_posts[-1])   # no such Workspace: the default

    def up(self, name="clip.wav", body=b"RIFFxxxx", **kw): return self.c.call("POST", "/uploads?name=%s&workspaceId=sounds" % name, body, kw.get("headers"))

    def test_adapters_list_and_unreachable_adapter_is_disabled(self):
        self.assertEqual(self.c.call("GET", "/adapters")[0], 401); self.signin()
        d = self.J(self.c.call("GET", "/adapters")[1]); self.assertEqual(d["accept"], [".wav"]); self.assertTrue(d["adapters"][0]["nonCommercial"])
        app.ADAPTERS = adapters.Registry("http://127.0.0.1:1"); d = self.J(self.c.call("GET", "/adapters")[1])
        self.assertFalse(d["adapters"][0]["enabled"]); self.assertEqual(d["accept"], [])

    def test_upload_ingests_keeps_no_file_and_is_private_to_the_owner(self):
        self.assertEqual(self.up()[0], 401); self.signin()
        s, raw, _ = self.up(); r = self.J(raw); self.assertEqual(s, 200, raw)
        self.assertEqual((r["kind"], r["adapter"], r["workspaceId"], r["nonCommercial"]), ("audio", "fake-audio", "sounds", True)); self.assertNotIn("owner", r)
        self.assertEqual(FakeAdapter.ingests, [("clip.wav", 8)])
        self.assertEqual(self.J(self.c.call("GET", "/uploads")[1])["uploads"][0]["id"], r["id"]); self.assertEqual(self.c.call("GET", "/uploads/" + r["id"])[0], 200)
        self.assertNotIn(b"RIFF", json.dumps(app.UPLOADS.rows).encode())                 # only the derived record is held
        app.UPLOADS.rows[r["id"]]["owner"] = "bob"                                           # someone else's record looks like a missing one
        self.assertEqual(self.c.call("GET", "/uploads/" + r["id"])[0], 404); self.assertEqual(self.c.call("DELETE", "/uploads/" + r["id"])[0], 404)
        app.UPLOADS.rows[r["id"]]["owner"] = "alice"; self.assertEqual(self.c.call("DELETE", "/uploads/" + r["id"])[0], 200); self.assertEqual(self.c.call("GET", "/uploads/" + r["id"])[0], 404)

    def test_upload_refusals_happen_before_the_body_is_read(self):
        self.signin()
        s, raw, _ = self.up("doc.pdf", headers={"Content-Type": "application/pdf"}); self.assertEqual(s, 415); self.assertEqual(self.J(raw)["error"]["detail"]["accepted"], [".wav"])
        self.assertEqual(self.up(body=b"x" * 1001)[0], 413); self.assertEqual(FakeAdapter.ingests, [])
        Fake.can_upload = False; s, raw, _ = self.up(); self.assertEqual((s, self.J(raw)["error"]["code"]), (403, "missing_grant")); self.assertEqual(FakeAdapter.ingests, [])
        Fake.can_upload = True; FakeAdapter.fail = 422; s, raw, _ = self.up(); self.assertEqual((s, self.J(raw)["error"]["message"]), (422, "bad audio"))
        self.assertEqual(self.J(self.c.call("GET", "/uploads")[1])["uploads"], [])        # a refused file leaves no record

    def test_upload_limits_and_expiry(self):
        self.signin()
        for _ in range(uploads.MAX_PER_USER): self.assertEqual(self.up()[0], 200)
        self.assertEqual(self.up()[0], 429)
        for r in app.UPLOADS.rows.values(): r["expiresAtEpoch"] = 0
        self.assertEqual(self.J(self.c.call("GET", "/uploads")[1])["uploads"], [])

    def who(self, name):
        c = Client(self.layer.server_port); s, raw, _ = c.call("POST", "/login", {"username": name, "password": "pw"}); self.assertEqual(s, 200, raw); return c

    def gps_upload(self, c, wid="treasury"):
        FakeAdapter.gps = True; r = self.J(c.call("POST", "/uploads?name=clip.wav&workspaceId=%s" % wid, b"RIFFxxxx")[1]); FakeAdapter.gps = False; return r["id"]

    def test_sharing_is_off_by_default_and_records_stay_private(self):
        a, b = self.who("alice"), self.who("bob"); rid = self.gps_upload(a)
        s, raw, _ = a.call("POST", "/uploads/%s/share" % rid, {"shared": True}); self.assertEqual((s, self.J(raw)["error"]["code"]), (409, "sharing_off"))
        d = self.J(b.call("GET", "/uploads")[1]); self.assertEqual((d["sharing"], d["shared"], d["uploads"]), ("off", [], []))
        self.assertEqual(self.J(a.call("GET", "/adapters")[1])["sharing"], "off")

    def test_shared_record_is_read_only_redacted_and_limited_to_the_workspace(self):
        os.environ["ABBA_UPLOAD_SHARING"] = "workspace"; Fake.user_ns = {"alice": [{"id": "treasury"}], "bob": [{"id": "treasury"}], "carol": [{"id": "bom"}]}
        a, b, c = self.who("alice"), self.who("bob"), self.who("carol"); rid = self.gps_upload(a)
        self.assertEqual(self.J(b.call("GET", "/uploads")[1])["shared"], [])                         # private until shared
        s, raw, _ = a.call("POST", "/uploads/%s/share" % rid, {"shared": True}); r = self.J(raw); self.assertEqual(s, 200, raw)
        self.assertTrue(r["shared"] and r["mine"] and r["sharedBy"] == "alice" and r["sharedAt"]); self.assertIn("gps", r["result"])               # the owner still sees the location
        d = self.J(b.call("GET", "/uploads")[1]); self.assertEqual([x["id"] for x in d["shared"]], [rid]); v = d["shared"][0]
        self.assertEqual((v["mine"], v["sharedBy"], v["workspaceId"]), (False, "alice", "treasury")); self.assertNotIn("gps", v["result"]); self.assertFalse(any("GPS" in n for n in v["notes"]))
        self.assertEqual(self.c.call("GET", "/uploads")[0], 401); self.assertEqual(self.J(c.call("GET", "/uploads")[1])["shared"], [])        # carol cannot use Treasury
        self.assertEqual(c.call("GET", "/uploads/" + rid)[0], 404); self.assertEqual(b.call("GET", "/uploads/" + rid)[0], 200)
        self.assertEqual(b.call("DELETE", "/uploads/" + rid)[0], 404); self.assertEqual(b.call("POST", "/uploads/%s/share" % rid, {"shared": False})[0], 404)   # read-only to them
        a.call("POST", "/uploads/%s/share" % rid, {"shared": False}); self.assertEqual(self.J(b.call("GET", "/uploads")[1])["shared"], []); self.assertEqual(b.call("GET", "/uploads/" + rid)[0], 404)

    def test_losing_the_workspace_or_turning_sharing_off_hides_it_again(self):
        os.environ["ABBA_UPLOAD_SHARING"] = "workspace"; Fake.user_ns = {"alice": [{"id": "treasury"}], "bob": [{"id": "treasury"}]}
        a, b = self.who("alice"), self.who("bob"); rid = self.gps_upload(a); a.call("POST", "/uploads/%s/share" % rid, {"shared": True})
        Fake.user_ns["bob"] = [{"id": "bom"}]; self.assertEqual(self.J(b.call("GET", "/uploads")[1])["shared"], [])               # the Server's rule changed
        Fake.user_ns["bob"] = [{"id": "treasury"}]; self.assertEqual(len(self.J(b.call("GET", "/uploads")[1])["shared"]), 1)
        os.environ["ABBA_UPLOAD_SHARING"] = "off"; self.assertEqual(self.J(b.call("GET", "/uploads")[1])["shared"], [])

    def test_sharing_never_widens_access(self):
        os.environ["ABBA_UPLOAD_SHARING"] = "workspace"; Fake.user_ns = {"alice": [{"id": "bom"}]}
        a = self.who("alice"); rid = self.gps_upload(a, "treasury")                                  # uploaded into a Workspace she cannot use
        s, raw, _ = a.call("POST", "/uploads/%s/share" % rid, {"shared": True}); self.assertEqual((s, self.J(raw)["error"]["code"]), (403, "workspace_not_yours"))
        rid2 = self.J(a.call("POST", "/uploads?name=x.wav", b"RIFFxxxx")[1])["id"]                    # no Workspace given and no all-data Workspace: nothing to share into
        s, raw, _ = a.call("POST", "/uploads/%s/share" % rid2, {"shared": True}); self.assertEqual((s, self.J(raw)["error"]["code"]), (400, "no_workspace"))
        self.assertEqual(a.call("POST", "/uploads/%s/share" % rid, {"shared": "yes"})[0], 400)
        Fake.can_upload = False; self.assertEqual(self.who("bob").call("POST", "/uploads?name=x.wav&workspaceId=treasury", b"RIFFxxxx")[0], 403)      # sharing does not grant uploads

    def test_upload_without_a_workspace_goes_to_all_data_when_there_is_one(self):
        os.environ["ABBA_UPLOAD_SHARING"] = "workspace"; Fake.user_ns = {"alice": [{"id": "all-data"}]}
        a = self.who("alice"); r = self.J(a.call("POST", "/uploads?name=x.wav", b"RIFFxxxx")[1]); self.assertEqual(r["workspaceId"], "all-data")

    def test_upload_admins_can_unshare_and_delete_shared_records_but_not_read_private_ones(self):
        os.environ["ABBA_UPLOAD_SHARING"] = "workspace"; os.environ["ABBA_UPLOAD_ADMINS"] = "carol"; Fake.user_ns = {"alice": [{"id": "treasury"}], "carol": [{"id": "bom"}]}
        a, c = self.who("alice"), self.who("carol"); private, shared = self.gps_upload(a), self.gps_upload(a); a.call("POST", "/uploads/%s/share" % shared, {"shared": True})
        d = self.J(c.call("GET", "/uploads")[1]); self.assertEqual([x["id"] for x in d["shared"]], [shared]); self.assertEqual(c.call("GET", "/uploads/" + private)[0], 404)
        self.assertEqual(c.call("DELETE", "/uploads/" + private)[0], 404); self.assertEqual(c.call("POST", "/uploads/%s/share" % private, {"shared": False})[0], 404)
        self.assertEqual(c.call("POST", "/uploads/%s/share" % shared, {"shared": True})[0], 404)           # an admin cannot share on someone's behalf
        self.assertEqual(c.call("POST", "/uploads/%s/share" % shared, {"shared": False})[0], 200); self.assertFalse(self.J(a.call("GET", "/uploads/" + shared)[1])["shared"])
        a.call("POST", "/uploads/%s/share" % shared, {"shared": True}); self.assertEqual(c.call("DELETE", "/uploads/" + shared)[0], 200); self.assertEqual(a.call("GET", "/uploads/" + shared)[0], 404)

    def test_sharing_does_not_extend_expiry_and_expired_records_vanish(self):
        os.environ["ABBA_UPLOAD_SHARING"] = "workspace"; Fake.user_ns = {"alice": [{"id": "treasury"}], "bob": [{"id": "treasury"}]}
        a, b = self.who("alice"), self.who("bob"); rid = self.gps_upload(a); before = app.UPLOADS.rows[rid]["expiresAtEpoch"]
        a.call("POST", "/uploads/%s/share" % rid, {"shared": True}); self.assertEqual(app.UPLOADS.rows[rid]["expiresAtEpoch"], before)
        app.UPLOADS.rows[rid]["expiresAtEpoch"] = 0; self.assertEqual(self.J(b.call("GET", "/uploads")[1])["shared"], [])

    def test_a_table_gets_a_server_copy_for_this_conversation_and_asking_uses_it(self):
        Fake.server_uploads.clear(); Fake.upload_refuse = None; Fake.ask_posts.clear(); self.signin(); FakeAdapter.kind, FakeAdapter.ext = "table", ".csv"
        try:
            self.assertEqual(self.c.call("GET", "/adapters")[0], 200); app.ADAPTERS = adapters.Registry("http://127.0.0.1:%d" % self.adapter.server_port)
            s, raw, _ = self.c.call("POST", "/uploads?name=pay.csv", b"a,b\n1,2\n", {"Content-Type": "text/csv"}); self.assertEqual(s, 200, raw); r = self.J(raw)
            self.assertEqual(Fake.server_uploads[-1][0]["filename"], "pay.csv"); self.assertEqual(Fake.server_uploads[-1][1], "alice"); self.assertIsNone(Fake.server_uploads[-1][0]["conversationId"])
            self.assertTrue(r["askable"]); self.assertTrue(r["askPrompts"]); self.assertNotIn("server", r); self.assertNotIn("su1", raw)       # the Server's id never reaches the browser
            self.assertTrue(any("this conversation only" in n for n in r["notes"]))
            n_ns = len(Fake.ns_posts); self.c.call("POST", "/ask", {"question": "total?", "uploadId": r["id"], "conversationId": "ignored"}); self.assertEqual(len(Fake.ns_posts), n_ns)      # asking about a file never switches Workspace
            self.assertEqual((Fake.ask_posts[-1]["uploadId"], Fake.ask_posts[-1]["conversationId"]), ("su1", "conv-u"))
            self.assertEqual(self.c.call("POST", "/ask", {"question": "total?", "uploadId": "up_nope"})[0], 404)
            bob = Client(self.layer.server_port); bob.call("POST", "/login", {"username": "bob", "password": "pw"})
            self.assertEqual(bob.call("POST", "/ask", {"question": "total?", "uploadId": r["id"]})[0], 404)                  # somebody else's record cannot be asked about
            self.c.call("POST", "/ask", {"question": "ordinary"}); self.assertGreater(len(Fake.ns_posts), n_ns)                  # an ordinary question switches Workspace, and the Server then forgets the file
            self.assertFalse(self.J(self.c.call("GET", "/uploads")[1])["uploads"][0]["askable"]); self.assertEqual(self.c.call("POST", "/ask", {"question": "total?", "uploadId": r["id"]})[0], 404)
            app.UPLOADS.rows[r["id"]]["server"]["gone"] = False; app.UPLOADS.rows[r["id"]]["server"]["untilEpoch"] = 0; self.assertEqual(self.c.call("POST", "/ask", {"question": "total?", "uploadId": r["id"]})[0], 404)
            self.assertFalse(self.J(self.c.call("GET", "/uploads")[1])["uploads"][0]["askable"])
            Fake.upload_refuse = "no grant"; r2 = self.J(self.c.call("POST", "/uploads?name=pay2.csv", b"a\n1\n", {"Content-Type": "text/csv"})[1])
            self.assertFalse(r2["askable"]); self.assertEqual(r2["askPrompts"], []); self.assertTrue(any("described only" in n for n in r2["notes"]))
            Fake.upload_refuse = None; n0 = len(Fake.server_uploads); r3 = self.J(self.c.call("POST", "/uploads?name=pay.tsv", b"a\tb\n", {"Content-Type": "text/tab-separated-values"})[1])
            self.assertEqual(len(Fake.server_uploads), n0); self.assertFalse(r3["askable"])                                   # a type the Server cannot read is not sent
        finally: FakeAdapter.kind, FakeAdapter.ext = "audio", ".wav"; app.ADAPTERS = adapters.Registry("http://127.0.0.1:%d" % self.adapter.server_port)

    def test_feedback_help_and_reusable_are_validated_and_relayed_as_the_signed_in_user(self):
        Fake.simple_posts.clear(); Fake.simple_refuse = None
        self.assertEqual(self.c.call("POST", "/feedback", {"queryId": "q1", "vote": "UP"})[0], 401); self.signin()
        s, raw, _ = self.c.call("POST", "/feedback", {"queryId": "q1", "vote": "DOWN", "category": "WRONG_VALUE", "note": " off by ten ", "question": "How many?", "answer": "5", "user": "mallory", "userId": "x"}); self.assertEqual(s, 200, raw)
        self.assertEqual(Fake.simple_posts[-1], ("/app/feedback", {"queryId": "q1", "vote": "DOWN", "category": "WRONG_VALUE", "note": "off by ten", "question": "How many?", "answer": "5"}, "alice"))
        s, raw, _ = self.c.call("POST", "/feedback", {"queryId": "q1", "vote": "DOWN", "reason": "WRONG_TIME_PERIOD", "note": "I meant this quarter"}); self.assertEqual(s, 200, raw)
        self.assertEqual(Fake.simple_posts[-1], ("/app/feedback", {"queryId": "q1", "vote": "DOWN", "reason": "WRONG_TIME_PERIOD", "note": "I meant this quarter"}, "alice"))
        self.assertEqual(self.c.call("POST", "/feedback", {"queryId": "q1", "vote": "DOWN", "reason": "BECAUSE"})[0], 400)
        for b in ({}, {"queryId": "q1"}, {"queryId": "q1", "vote": "MAYBE"}, {"queryId": "q1", "vote": "UP", "category": "RUDE"}, {"queryId": "q1", "vote": "UP", "note": "x" * 2001}, {"queryId": ["q"], "vote": "UP"}):
            self.assertEqual(self.c.call("POST", "/feedback", b)[0], 400, b)
        self.assertEqual(self.c.call("POST", "/help", {"message": "  I need the Q3 table  ", "who": "x"})[0], 200); self.assertEqual(Fake.simple_posts[-1], ("/app/help-request", {"message": "I need the Q3 table"}, "alice"))
        for b in ({}, {"message": "  "}, {"message": "x" * 2001}): self.assertEqual(self.c.call("POST", "/help", b)[0], 400)
        s, raw, _ = self.c.call("POST", "/reusable", {"question": "Top suppliers?", "sql": "SELECT 1", "approved": True}); self.assertEqual(s, 200); self.assertEqual(self.J(raw), {"success": True, "alreadySaved": False})
        self.assertEqual(Fake.simple_posts[-1], ("/app/questions/save-as-reusable", {"question": "Top suppliers?", "sql": "SELECT 1"}, "alice"))
        self.assertEqual(self.c.call("POST", "/reusable", {"question": "q"})[0], 400)
        Fake.simple_refuse = "You are not allowed to save questions."; s, raw, _ = self.c.call("POST", "/reusable", {"question": "q", "sql": "s"}); self.assertEqual(s, 422); self.assertIn("not allowed", self.J(raw)["error"]["message"]); Fake.simple_refuse = None

    def test_workflow_routes_relay_as_the_signed_in_user_and_only_the_allowed_fields(self):
        self.assertEqual(self.c.call("GET", "/workflows/queue")[0], 401); self.signin()
        d = self.J(self.c.call("GET", "/workflows/definitions")[1]); self.assertEqual(d["definitions"][0]["keyField"], "payment_id")
        self.assertEqual(self.J(self.c.call("GET", "/workflows/queue")[1])["count"], 1)
        self.assertEqual(self.J(self.c.call("GET", "/workflows/run-1")[1])["run"]["stage"], "awaiting_approval")
        s, raw, _ = self.c.call("POST", "/workflows/start", {"definition": "payment-exception", "key": 35, "user": "mallory", "initiator": "x"}); self.assertEqual(s, 201, raw)
        self.assertEqual(Fake.wf_posts[-1], ("/app/workflows/start", {"definition": "payment-exception", "key": "35"}, "alice"))      # no field that names a user goes upstream
        self.c.call("POST", "/workflows/run-1/approve", {"payloadHash": "ab" * 32, "user": "mallory"}); self.assertEqual(Fake.wf_posts[-1], ("/app/workflows/runs/run-1/approve", {"payloadHash": "ab" * 32}, "alice"))
        self.c.call("POST", "/workflows/run-1/reject", {"reason": "  not verified  "}); self.assertEqual(Fake.wf_posts[-1], ("/app/workflows/runs/run-1/reject", {"reason": "not verified"}, "alice"))

    def test_workflow_input_is_checked_before_anything_is_sent(self):
        self.signin()
        for path, body in (("/workflows/start", {}), ("/workflows/start", {"definition": "d"}), ("/workflows/start", {"definition": "d", "key": ""}), ("/workflows/start", {"definition": ["d"], "key": "1"}),
                           ("/workflows/run-1/approve", {}), ("/workflows/run-1/approve", {"payloadHash": "not hex!"}), ("/workflows/run-1/approve", {"payloadHash": "ab"}),
                           ("/workflows/run-1/reject", {}), ("/workflows/run-1/reject", {"reason": "   "}), ("/workflows/run-1/reject", {"reason": "x" * 1001})):
            self.assertEqual(self.c.call("POST", path, body)[0], 400, (path, body))
        self.assertEqual(Fake.wf_posts, [])
        for bad in ("../x", "a/b", "run 1", "x" * 81): self.assertEqual(self.c.call("GET", "/workflows/" + bad.replace(" ", "%20"))[0], 404)
        self.assertEqual(self.c.call("POST", "/workflows/run-1/delete", {})[0], 404)

    def test_server_refusals_keep_their_codes_and_status(self):
        self.signin()
        for st, code, extra in ((403, "missing_grant", {"grant": "canApprove"}), (403, "initiator_cannot_approve", {}), (403, "non_human_identity", {}), (403, "already_approved", {}),
                                (409, "payload_hash_mismatch", {}), (409, "not_awaiting_approval", {}), (502, "engine_unavailable", {})):
            Fake.wf_refuse = (st, code, extra); s, raw, _ = self.c.call("POST", "/workflows/run-1/approve", {"payloadHash": "ab" * 32}); e = self.J(raw)["error"]
            self.assertEqual((s, e["code"]), (st, code)); self.assertIn(code, e["message"])
            if extra: self.assertEqual(e["detail"], extra)

    def test_workflows_off_is_a_clear_404_and_a_lost_server_session_signs_out(self):
        self.signin(); Fake.wf_off = True
        for m, p, b in (("GET", "/workflows/definitions", None), ("GET", "/workflows/queue", None), ("POST", "/workflows/start", {"definition": "d", "key": "1"})):
            s, raw, _ = self.c.call(m, p, b); self.assertEqual((s, self.J(raw)["error"]["code"]), (404, "workflows_off"))
        Fake.wf_off = False; app.SESSIONS[next(iter(app.SESSIONS))].cookie = "gone"
        self.assertEqual(self.c.call("GET", "/workflows/queue")[0], 401)

    def test_approving_and_starting_are_never_tools(self):
        ops = {o["name"]: o for o in tools.load_contract()["operations"]}
        for n in ("approve_workflow", "reject_workflow", "start_workflow"): self.assertTrue(ops[n]["implemented"] and not ops[n]["tool"], n)
        names = [t["name"] for t in tools.tool_list()]; self.assertFalse([n for n in names if "approve" in n or "reject" in n or "start" in n])

    def test_workflow_posts_need_the_csrf_header(self):
        self.signin(); c = http.client.HTTPConnection("127.0.0.1", self.layer.server_port)
        c.request("POST", "/workflows/run-1/approve", json.dumps({"payloadHash": "ab" * 32}), {"Cookie": self.c.cookie, "Content-Type": "application/json"}); self.assertEqual(c.getresponse().status, 403); self.assertEqual(Fake.wf_posts, [])

    def test_share_needs_the_csrf_header(self):
        os.environ["ABBA_UPLOAD_SHARING"] = "workspace"; self.signin(); rid = self.J(self.up()[1])["id"]
        c = http.client.HTTPConnection("127.0.0.1", self.layer.server_port); c.request("POST", "/uploads/%s/share" % rid, b"{}", {"Cookie": self.c.cookie}); self.assertEqual(c.getresponse().status, 403)

    def test_delete_needs_the_csrf_header(self):
        self.signin(); rid = self.J(self.up()[1])["id"]
        c = http.client.HTTPConnection("127.0.0.1", self.layer.server_port); c.request("DELETE", "/uploads/" + rid, headers={"Cookie": self.c.cookie}); self.assertEqual(c.getresponse().status, 403)

    def test_static_ui_is_served_with_spa_fallback_and_no_path_escape(self):
        d = tempfile.mkdtemp(); os.makedirs(d + "/assets"); open(d + "/index.html", "w").write("<html>abba</html>"); open(d + "/assets/a.js", "w").write("x=1")
        with open(os.path.join(os.path.dirname(d), "secret.txt"), "w") as sf: sf.write("secret"); app.WEB_DIST = d; self.addCleanup(setattr, app, "WEB_DIST", "/nonexistent")
        s, raw, r = self.c.call("GET", "/"); self.assertEqual((s, raw), (200, "<html>abba</html>")); self.assertIn("default-src 'self'", r.getheader("Content-Security-Policy"))
        self.assertEqual(self.c.call("GET", "/assets/a.js")[1], "x=1")
        self.assertEqual(self.c.call("GET", "/some/deep/link")[1], "<html>abba</html>")      # unknown path -> the page
        s, raw, _ = self.c.call("GET", "/..%2Fsecret.txt"); self.assertNotIn("secret", raw)
        s, raw, _ = self.c.call("GET", "/app/whoami"); self.assertEqual(s, 404)                 # never the page for Server-owned prefixes
        self.assertEqual(self.c.call("GET", "/health")[0], 200)                                 # API routes win over the page

if __name__ == "__main__": unittest.main()

class TlsTest(unittest.TestCase):
    """ABBA_TLS_CERT and ABBA_TLS_KEY make the layer serve HTTPS (TLS 1.2 or later) and mark its session cookie Secure; without them it serves plain HTTP exactly as before."""
    def test_https_when_a_certificate_is_given_and_plain_http_otherwise(self):
        import shutil, ssl, subprocess, urllib.request
        if not shutil.which("openssl"): self.skipTest("openssl is not installed")
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True)
        crt, key = os.path.join(d, "c.pem"), os.path.join(d, "k.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", crt, "-days", "2", "-subj", "/CN=abba"], check=True, capture_output=True)
        old = (app.TLS_CERT, app.TLS_KEY, app.SECURE)
        self.addCleanup(lambda: setattr(app, "TLS_CERT", old[0]) or setattr(app, "TLS_KEY", old[1]) or setattr(app, "SECURE", old[2]))
        app.TLS_CERT, app.TLS_KEY = crt, key
        srv = app.make_server(0); threading.Thread(target=srv.serve_forever, daemon=True).start(); self.addCleanup(srv.shutdown); self.addCleanup(srv.server_close)
        port = srv.server_address[1]; ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
        r = urllib.request.urlopen("https://127.0.0.1:%d/health" % port, context=ctx, timeout=10); self.assertEqual(json.loads(r.read())["ok"], True)
        with self.assertRaises(Exception): urllib.request.urlopen("http://127.0.0.1:%d/health" % port, timeout=5)           # a plain-HTTP client is not served
    def test_the_session_cookie_is_secure_only_with_tls(self):
        self.assertEqual(app.SECURE, "")                                                                                    # these tests run without a certificate

