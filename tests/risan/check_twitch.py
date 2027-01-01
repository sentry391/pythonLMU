import sys, types, socket, threading, time, json
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import parse_qs
sys.path.insert(0, sys.argv[1])
lg = types.ModuleType("loguru")
class _L:
    def __getattr__(self, n): return lambda *a, **k: None
lg.logger = _L(); sys.modules["loguru"] = lg
from services.twitch import TwitchChat, ChatVote, TwitchPredictions, parse_line, prediction_outcomes
# --- parser
print(parse_line("@badge-info=;color=#FF0000 :pepe!pepe@pepe.tmi.twitch.tv PRIVMSG #oscarrisan :!sigue 50"))
# --- IRC falso
srv = socket.socket(); srv.bind(("127.0.0.1", 16667)); srv.listen(1); got = []
def irc():
    c, _ = srv.accept(); data = b""
    while b"JOIN" not in data: data += c.recv(1024)
    got.append(data.decode())
    c.sendall(b":tmi.twitch.tv 366 justinfan :End of /NAMES list\r\nPING :tmi.twitch.tv\r\n")
    badges = {"ana": "subscriber/6", "luis": "subscriber/0,premium/1", "eva": "founder/0", "troll": "premium/1", "x": "subscriber/1"}
    for u, m in [("ana","!sigue 50"),("luis","!sigue #6"),("eva","!SIGUE 50"),("ana","!sigue 6"),("bot","hola"),("x","!sigue 999"),
                 ("troll","!sigue 50"),("mirón","!sigue 50")]:
        tag = f"@badge-info=;badges={badges.get(u, '')};color=#FF0000 " if u != "mirón" else ""
        c.sendall(f"{tag}:{u}!{u}@{u}.tmi.twitch.tv PRIVMSG #oscarrisan :{m}\r\n".encode())
    time.sleep(0.3); pong = c.recv(1024); got.append(pong.decode()); time.sleep(2)
threading.Thread(target=irc, daemon=True).start()
vote = ChatVote(window=1.0, hold=5, cooldown=5); vote.enabled = True
chat = TwitchChat(vote.on_message, host="127.0.0.1", port=16667, use_tls=False)
chat.set_channel("OscarRisan"); time.sleep(0.8)
assert "CAP REQ :twitch.tv/tags" in got[0], "pide las insignias"
print("estado chat:", chat.status, "| login:", "NICK justinfan" in got[0] and "JOIN #oscarrisan" in got[0], "| pong:", got[1].strip() if len(got)>1 else None)
print("votos abiertos:", vote.snapshot())
time.sleep(0.4); w = vote.tick({"50", "6"})
print("ganador:", w)
assert w["number"] == "6" and w["votes"] == 2 and w["total"] == 3, w   # ana cambia su voto a 6; el 999 no cuenta; troll y mirón no son suscriptores
vote.on_message("z", "!sigue 6", badges={"subscriber"}); assert not vote.snapshot()["open"], "bloqueado mientras dura el ganador"
# solo suscriptores: desactivado deja votar a todos
v2 = ChatVote(window=1.0); v2.enabled = True
v2.on_message("nadie", "!sigue 7", badges=set()); assert not v2.snapshot()["open"]
v2.on_message("dueño", "!sigue 7", badges={"broadcaster"}); assert v2.snapshot()["open"]
v3 = ChatVote(window=1.0); v3.enabled = True; v3.subs_only = False
v3.on_message("nadie", "!sigue 7"); assert v3.snapshot()["open"]
from services.twitch import parse_badges
assert parse_badges("@badge-info=subscriber/14;badges=subscriber/12,premium/1;color= :a!a@a PRIVMSG #c :hola") == {"subscriber", "premium"}
print("solo suscriptores: OK")
chat.stop()
# --- API falsa (device flow + helix)
state = {"polls": 0, "patched": None, "refreshed": 0}
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def reply(self, code, obj):
        b = json.dumps(obj).encode(); self.send_response(code); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(b))); self.end_headers(); self.wfile.write(b)
    def body(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        return {k: v[0] for k, v in parse_qs(raw).items()} if "urlencoded" in self.headers.get("Content-Type","") else json.loads(raw or "{}")
    def do_POST(self):
        b = self.body()
        if self.path == "/id/device": return self.reply(200, {"device_code":"DC","user_code":"ABCD-1234","verification_uri":"https://www.twitch.tv/activate","interval":1,"expires_in":60})
        if self.path == "/id/token":
            if b.get("grant_type") == "refresh_token":
                state["refreshed"] += 1; return self.reply(200, {"access_token":"T2","refresh_token":"R2","expires_in":14400})
            state["polls"] += 1
            if state["polls"] < 2: return self.reply(400, {"status":400,"message":"authorization_pending"})
            return self.reply(200, {"access_token":"T1","refresh_token":"R1","expires_in":14400})
        if self.path == "/api/predictions":
            assert self.headers["Authorization"].startswith("Bearer ") and self.headers["Client-Id"] == "CID"
            assert len(b["title"]) <= 45 and 2 <= len(b["outcomes"]) <= 10
            return self.reply(200, {"data":[{"id":"PRED1","title":b["title"],"outcomes":[{"id":f"o{i}","title":o["title"]} for i,o in enumerate(b["outcomes"])]}]})
    def do_GET(self):
        if self.path == "/api/users":
            if self.headers["Authorization"] == "Bearer T1" and state["refreshed"] == 0 and state.get("force401"):
                return self.reply(401, {"message":"Invalid OAuth token"})
            return self.reply(200, {"data":[{"id":"123","login":"oscarrisan"}]})
    def do_PATCH(self):
        state["patched"] = self.body(); self.reply(200, {"data":[{}]})
api = ThreadingHTTPServer(("127.0.0.1", 18090), H); threading.Thread(target=api.serve_forever, daemon=True).start()
saved = {}
tp = TwitchPredictions(load=lambda: {"client_id":"CID"}, save=saved.update, id_base="http://127.0.0.1:18090/id", api_base="http://127.0.0.1:18090/api")
assert tp.start_login(background=False); print("código:", tp.device["user_code"], tp.status)
for _ in range(40):
    if tp.cfg["login"]: break
    time.sleep(0.1)
print("tras aprobar:", tp.status, "| guardado:", saved.get("login"), saved.get("access_token"))
from types import SimpleNamespace as C
st = [C(driver_name=n, car_class="Hypercar", position_in_class=i+1) for i, n in enumerate(["Fuoco","Estre","Buemi","Bamber","Calado"])] + [C(driver_name="Serra", car_class="GT3", position_in_class=1)]
outs = prediction_outcomes(st, "Hypercar"); print("opciones:", outs)
p = tp.create("¿Quién gana en Hypercar?", outs, 300); print("predicción:", p["id"], list(p["outcomes"]))
print(tp.end("Estre"), state["patched"])
assert state["patched"]["status"] == "RESOLVED" and state["patched"]["winning_outcome_id"] == "o1"
tp.create("X", ["A","B"]); print(tp.end("Nadie"), state["patched"]["status"])
tp.cfg["expires_at"] = 0; tp._api("GET", "users"); print("renovado:", state["refreshed"], tp.cfg["access_token"])
api.shutdown(); print("OK twitch")
