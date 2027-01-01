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
inst = uuid.uuid4().hex
def provider():
    now = stop.now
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
# El bucle espera tres segundos por lectura. Avanzar el reloj simulado con
# esa misma cadencia mantiene la cobertura sin depender de la carga del equipo.
class Clock:
    def __init__(self, step):
        self.now, self.step, self.frames = 5000, step, []

    def is_set(self):
        return self.now > 5120

    def wait(self, seconds):
        with N.LOCK:
            self.frames.append((self.now, N.STATE.get("title"), N.STATE.get("story")))
        self.now += self.step

for step in (3, 30):
    stop = Clock(step)
    v = FakeVoice("en")
    N.poll(False, stop, provider=provider, live_voice=v, diagnostics=False)
    changes = [f for f in stop.frames if f[1] == "WEATHER CHANGE"]
    if step == 30:
        assert not changes, "No inferir lluvia entre lecturas separadas por 30 segundos"
        continue
    assert stop.frames[0][1] == "BATTLE FOR THE LEAD"
    assert changes and changes[0][0] >= 5060, "aviso de lluvia confirmado en inglés"
    assert "Rain is starting to fall" in changes[0][2] and "20 percent" in changes[0][2], changes
    assert stop.frames[-1][1] == "BATTLE FOR THE LEAD"
    assert len({d.get("_bulletin_at") for d in v.seen if d["title"] == "CAMBIO METEOROLÓGICO"}) == 1
print("OK poll")
