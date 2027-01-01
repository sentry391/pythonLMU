import sys, threading, time, uuid
sys.path.insert(0, sys.argv[1])
from narrador_lmu import narrador as N
from narrador_lmu.voice_preferences import VoicePreferences
class FakeVoice:
    def __init__(self, lang): self.p = VoicePreferences(language=lang); self.seen = []
    def preferences(self): return self.p
    def observe(self, ident, data): self.seen.append(data)
    def reset(self): pass
    def diagnostic_snapshot(self): return dict(generation=0, mode="voice", active=False, pending=0, error=None, counts={}, last_duration_ms=None, last_started=None, last_finished=None)
def run(**kw):
    stop = threading.Event(); t = threading.Thread(target=N.poll, kwargs=dict(stop=stop, **kw), daemon=True); t.start()
    time.sleep(kw.pop("_wait", 2.5)) if False else time.sleep(2.5); stop.set(); t.join(5)
    with N.LOCK: return dict(N.STATE)
v = FakeVoice("en"); s = run(demo=True, live_voice=v)
print("demo EN:", s.get("status"), "|", s.get("title"), "|", s.get("story"))
assert s.get("lang") == "en" and not __import__("narrador_lmu.idioma", fromlist=["x"]).looks_spanish(s.get("story", ""))
v = FakeVoice("es"); s = run(demo=True, live_voice=v); print("demo ES:", s.get("title"), "|", s.get("story")); assert "lang" not in s
# formato del puente real del programa (con lluvia)
inst = uuid.uuid4().hex; t0 = time.monotonic()
def provider():
    now = 5000 + (time.monotonic() - t0) * 10
    return {"schema": "narrador.lmu.v1", "instance": inst, "status": "live", "generation": 1, "age_s": 0.1,
            "session": dict(session="RACE", trackName="Spa", currentEventTime=now, startEventTime=0, gamePhase=5,
                            yellowFlagState="NONE", raining=0.0 if now < 5050 else 0.6, pathWetness=0.2),
            "standings": [dict(slotId=1, driverName="A. Fuoco", carClass="Hypercar", position=1, lapsCompleted=20, bestLapTime=207.4,
                               lastLapTime=208.0, pitting=False, inGarageStall=False, disconnected=False, suspended=False, finishStatus="",
                               underYellow=False, lapsBehindNext=0, lapsBehindLeader=0, timeBehindLeader=0, timeBehindNext=0, vehicleName="F", focus=True, hasFocus=True),
                          dict(slotId=2, driverName="K. Estre", carClass="Hypercar", position=2, lapsCompleted=20, bestLapTime=207.6,
                               lastLapTime=208.1, pitting=False, inGarageStall=False, disconnected=False, suspended=False, finishStatus="",
                               underYellow=False, lapsBehindNext=0, lapsBehindLeader=0, timeBehindLeader=0.8, timeBehindNext=0.8, vehicleName="P", focus=False, hasFocus=False)],
            "incidents": []}
v = FakeVoice("en"); stop = threading.Event()
th = threading.Thread(target=N.poll, kwargs=dict(demo=False, stop=stop, provider=provider, live_voice=v), daemon=True); th.start()
titles = set()
for _ in range(56):
    time.sleep(0.25)
    with N.LOCK: titles.add((N.STATE.get("title"), N.STATE.get("story")))
stop.set(); th.join(5)
for t in sorted(titles, key=str): print("puente EN:", t)
assert any(t[0] == "WEATHER CHANGE" for t in titles), "aviso de lluvia en ingles"
print("OK poll")
