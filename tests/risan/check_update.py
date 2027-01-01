"""Aviso de version nueva de pythonLMU (GitHub simulado)."""
import sys, types, json, threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
sys.path.insert(0, sys.argv[1])
lg = types.ModuleType("loguru")
class _L:
    def __getattr__(self, n): return lambda *a, **k: None
lg.logger = _L(); sys.modules["loguru"] = lg
from services.update_check import UpdateCheck, BASE_COMMIT
reply = {}
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        assert self.headers.get("User-Agent")
        b = json.dumps(reply).encode(); self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_address[1]}/commits/main"
reply.update(sha=BASE_COMMIT, commit={"message": "Beta 10", "committer": {"date": "2026-12-19T16:29:43Z"}})
u = UpdateCheck(api_url=url); u.check(); print("misma version:", u.status); assert not u.available
# El último commit de main incluido en la integración no es una actualización.
reply.update(sha="8d9ef121156f245e58199258861c3304815e5174", commit={"committer": {"date": "2026-12-20T14:14:52Z"}})
u.check()
assert not u.available
reply.update(sha="abc1234def", commit={"message": "Beta 11: nuevas camaras\n\ndetalle", "committer": {"date": "2026-12-22T10:00:00Z"}})
u = UpdateCheck(api_url=url); u.check(); print("nueva:", u.status, "|", u.title, "|", u.date); assert u.available and u.title == "Beta 11: nuevas camaras"
u = UpdateCheck(api_url="http://127.0.0.1:1/x"); u.check(); print("sin internet:", u.status); assert not u.available
srv.shutdown(); print("OK aviso de version")
