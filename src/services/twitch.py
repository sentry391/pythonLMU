"""Twitch - Risan Apps: el chat elige coche (!sigue 50) y predicciones automaticas.

- El chat se lee como invitado anonimo (no hace falta iniciar sesion).
- Las predicciones usan la API oficial (Helix) con inicio de sesion por codigo
  de dispositivo: el programa muestra un codigo y se aprueba en twitch.tv,
  sin escribir la contraseña en el programa.
Todo va en hilos propios; el panel solo lee el estado.
"""
import json
import random
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from loguru import logger

IRC_HOST, IRC_PORT = "irc.chat.twitch.tv", 6697
ID_BASE = "https://id.twitch.tv/oauth2"
API_BASE = "https://api.twitch.tv/helix"
SCOPES = "channel:manage:predictions"


# ================================================================ chat
_PRIVMSG = re.compile(r"^(?:@\S+ )?:(?P<user>[^!\s]+)!\S+ PRIVMSG #\S+ :(?P<text>.*)$")


def parse_line(line):
    m = _PRIVMSG.match(line.strip())
    return (m.group("user").lower(), m.group("text")) if m else None


# Insignias que cuentan como suscriptor (tu canal tambien cuenta).
SUB_BADGES = {"subscriber", "founder", "broadcaster"}


def parse_badges(line):
    """Insignias del mensaje (con la etiqueta 'badges' de Twitch): {'subscriber', 'vip', ...}."""
    if not line.startswith("@"):
        return set()
    tags = line[1:].split(" ", 1)[0]
    for tag in tags.split(";"):
        key, _, value = tag.partition("=")
        if key == "badges":
            return {b.split("/", 1)[0] for b in value.split(",") if b}
    return set()


class TwitchChat:
    """Lectura anonima del chat por IRC."""

    def __init__(self, on_message, host=IRC_HOST, port=IRC_PORT, use_tls=True):
        self.on_message = on_message
        self.host, self.port, self.use_tls = host, port, use_tls
        self.channel = ""
        self.status = "desactivado"
        self.error = ""
        self._stop = threading.Event()
        self._restart = threading.Event()
        self._thread = None

    def set_channel(self, channel):
        channel = (channel or "").strip().lstrip("#").lower()
        if channel != self.channel:
            self.channel = channel
            self._restart.set()
        if channel and self._thread is None:
            self._thread = threading.Thread(target=self._run, name="twitch-chat", daemon=True)
            self._thread.start()

    def stop(self):
        self._stop.set()
        self._restart.set()

    def _run(self):
        while not self._stop.is_set():
            if not self.channel:
                self.status = "desactivado"
                self._restart.wait(1.0)
                self._restart.clear()
                continue
            sock = None
            try:
                self.status = "conectando..."
                raw = socket.create_connection((self.host, self.port), timeout=10)
                sock = ssl.create_default_context().wrap_socket(raw, server_hostname=self.host) if self.use_tls else raw
                sock.settimeout(1.0)
                nick = f"justinfan{random.randint(10000, 99999)}"
                channel = self.channel
                # Con las etiquetas, cada mensaje trae las insignias (suscriptor, etc.).
                sock.sendall(f"CAP REQ :twitch.tv/tags\r\nNICK {nick}\r\nJOIN #{channel}\r\n".encode())
                self._restart.clear()
                buf = b""
                last_data = time.monotonic()
                while not self._stop.is_set() and not self._restart.is_set():
                    try:
                        chunk = sock.recv(4096)
                    except socket.timeout:
                        if time.monotonic() - last_data > 360:
                            raise ConnectionError("Sin datos del chat")
                        continue
                    if not chunk:
                        raise ConnectionError("El chat cerró la conexión")
                    last_data = time.monotonic()
                    buf += chunk
                    while b"\r\n" in buf:
                        line, buf = buf.split(b"\r\n", 1)
                        text = line.decode("utf-8", "replace")
                        if text.startswith("PING"):
                            sock.sendall(("PONG" + text[4:] + "\r\n").encode())
                        elif " 366 " in text or " JOIN #" in text:
                            self.status = f"conectado a #{channel}"
                            self.error = ""
                        else:
                            msg = parse_line(text)
                            if msg:
                                self.on_message(*msg, badges=parse_badges(text))
            except Exception as exc:
                self.status = "sin conexión"
                self.error = str(exc) or type(exc).__name__
                self._restart.wait(5.0)
                self._restart.clear()
            finally:
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass


class ChatVote:
    """Votacion !sigue <dorsal>. La primera orden abre una ventana de votos;
    al cerrarla gana el dorsal mas votado (un voto por persona)."""

    def __init__(self, command="!sigue", window=40.0, hold=60.0, cooldown=30.0):
        self.command = command
        self.window, self.hold, self.cooldown = window, hold, cooldown
        self.enabled = False
        self.subs_only = True   # solo suscriptores (y el dueño del canal)
        self._lock = threading.Lock()
        self._votes = {}
        self._opened = None
        self._closed_until = 0.0
        self.winner = None   # dict(number, votes, until)

    def on_message(self, user, text, now=None, badges=None):
        if not self.enabled:
            return
        if self.subs_only and not (set(badges or ()) & SUB_BADGES):
            return
        parts = text.strip().split()
        if len(parts) < 2 or parts[0].lower() not in (self.command, "!follow"):
            return
        number = parts[1].lstrip("#")
        if not number.isdigit() or len(number) > 3:
            return
        now = time.monotonic() if now is None else now
        with self._lock:
            if now < self._closed_until:
                return
            if self._opened is None:
                self._opened = now
            self._votes[user] = number

    def tick(self, valid_numbers, now=None):
        """Llamar desde el panel. Devuelve el ganador al cerrar la votacion."""
        now = time.monotonic() if now is None else now
        with self._lock:
            if self.winner and now >= self.winner["until"]:
                self.winner = None
            if self._opened is None or now - self._opened < self.window:
                return None
            tally = {}
            for number in self._votes.values():
                if number in valid_numbers:
                    tally[number] = tally.get(number, 0) + 1
            self._votes.clear()
            self._opened = None
            if not tally:
                return None
            number, votes = max(tally.items(), key=lambda kv: (kv[1], -int(kv[0])))
            self.winner = dict(number=number, votes=votes, until=now + self.hold, total=sum(tally.values()))
            self._closed_until = now + self.hold + self.cooldown
            return self.winner

    def snapshot(self, now=None, valid_numbers=None):
        now = time.monotonic() if now is None else now
        with self._lock:
            tally = {}
            for number in self._votes.values():
                if valid_numbers is None or number in valid_numbers:
                    tally[number] = tally.get(number, 0) + 1
            top = sorted(tally.items(), key=lambda kv: -kv[1])[:5]
            return dict(enabled=self.enabled, command=self.command,
                        open=self._opened is not None,
                        seconds_left=max(0, round(self.window - (now - self._opened))) if self._opened is not None else 0,
                        votes=[dict(number=n, votes=v) for n, v in top],
                        winner=dict(self.winner, seconds_left=max(0, round(self.winner["until"] - now))) if self.winner else None,
                        blocked=max(0, round(self._closed_until - now)) if now < self._closed_until and not self.winner else 0)


# ======================================================== predicciones
class TwitchApiError(RuntimeError):
    pass


def _http(method, url, data=None, headers=None, form=False, timeout=10):
    body = None
    headers = dict(headers or {})
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            payload = json.loads(raw) if raw else {}
        except ValueError:
            payload = {"message": raw.decode("utf-8", "replace")[:200]}
        return exc.code, payload
    except (urllib.error.URLError, OSError, ValueError) as exc:
        # Sin internet o Twitch no responde: nunca romper el panel.
        return 0, {"message": f"sin conexión con Twitch ({getattr(exc, 'reason', exc)})"}


class TwitchPredictions:
    """Inicio de sesion por codigo + crear y resolver predicciones."""

    def __init__(self, load=None, save=None, id_base=ID_BASE, api_base=API_BASE):
        self._save = save or (lambda cfg: None)
        self.cfg = dict(client_id="", access_token="", refresh_token="", expires_at=0.0,
                        user_id="", login="", enabled=False, car_class="Hypercar")
        self.cfg.update(load() if load else {})
        self.id_base, self.api_base = id_base, api_base
        self.status = "conectado como " + self.cfg["login"] if self.cfg["access_token"] else "sin iniciar sesión"
        self.error = ""
        self.device = None       # dict(user_code, verification_uri, expires)
        self.current = None      # prediccion activa: dict(id, outcomes{title:id}, title)
        self._lock = threading.Lock()

    def _store(self):
        self._save({k: v for k, v in self.cfg.items()})

    def configure(self, **changes):
        self.cfg.update(changes)
        self._store()

    # ------------------------------------------------------ inicio sesion
    def start_login(self, poll=True, background=True):
        """Pide el codigo a Twitch. Por defecto en segundo plano (no bloquea el panel)."""
        client_id = self.cfg["client_id"].strip()
        if not client_id:
            self.error = "Falta el Client ID de tu aplicación de Twitch"
            return False
        if background:
            self.status = "pidiendo código a Twitch..."
            threading.Thread(target=self.start_login, kwargs=dict(poll=poll, background=False),
                             name="twitch-login-start", daemon=True).start()
            return True
        code, data = _http("POST", f"{self.id_base}/device", {"client_id": client_id, "scopes": SCOPES}, form=True)
        if code != 200 or "device_code" not in data:
            self.error = f"Twitch rechazó el inicio de sesión: {data.get('message', code)}"
            self.status = "sin iniciar sesión"
            return False
        self.device = dict(user_code=data["user_code"], verification_uri=data["verification_uri"],
                           expires=time.monotonic() + float(data.get("expires_in", 1800)))
        self.status = "esperando aprobación en twitch.tv"
        self.error = ""
        if poll:
            threading.Thread(target=self._poll_login, args=(data["device_code"], float(data.get("interval", 5))),
                             name="twitch-login", daemon=True).start()
        return True

    def _poll_login(self, device_code, interval):
        while self.device and time.monotonic() < self.device["expires"]:
            time.sleep(max(1.0, interval))
            code, data = _http("POST", f"{self.id_base}/token", {
                "client_id": self.cfg["client_id"], "scopes": SCOPES, "device_code": device_code,
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code"}, form=True)
            if code == 200 and data.get("access_token"):
                self._set_tokens(data)
                self.device = None
                try:
                    self._load_user()
                    self.status = "conectado como " + self.cfg["login"]
                except Exception as exc:
                    self.error = str(exc)
                return
            message = str(data.get("message", ""))
            if "pending" in message or code == 429:
                continue
            if "slow_down" in message:
                interval += 5
                continue
            self.error = f"Inicio de sesión cancelado: {message or code}"
            break
        self.device = None
        if not self.cfg["access_token"]:
            self.status = "sin iniciar sesión"

    def _set_tokens(self, data):
        self.cfg["access_token"] = data["access_token"]
        self.cfg["refresh_token"] = data.get("refresh_token", self.cfg["refresh_token"])
        self.cfg["expires_at"] = time.time() + float(data.get("expires_in", 3600)) - 60
        self._store()

    def _refresh(self):
        code, data = _http("POST", f"{self.id_base}/token", {
            "client_id": self.cfg["client_id"], "grant_type": "refresh_token",
            "refresh_token": self.cfg["refresh_token"]}, form=True)
        if code != 200 or not data.get("access_token"):
            self.cfg["access_token"] = ""
            self._store()
            self.status = "sin iniciar sesión"
            raise TwitchApiError("La sesión de Twitch ha caducado; vuelve a iniciar sesión")
        self._set_tokens(data)

    def logout(self):
        self.configure(access_token="", refresh_token="", user_id="", login="")
        self.status = "sin iniciar sesión"

    def _api(self, method, path, data=None):
        if not self.cfg["access_token"]:
            raise TwitchApiError("Inicia sesión en Twitch primero")
        if time.time() >= float(self.cfg.get("expires_at") or 0):
            self._refresh()
        for attempt in (1, 2):
            code, payload = _http(method, f"{self.api_base}/{path}", data, headers={
                "Authorization": "Bearer " + self.cfg["access_token"], "Client-Id": self.cfg["client_id"]})
            if code == 401 and attempt == 1:
                self._refresh()
                continue
            if code >= 300:
                raise TwitchApiError(payload.get("message") or f"Error {code} de Twitch")
            return payload
        raise TwitchApiError("Twitch no acepta la sesión")

    def _load_user(self):
        user = self._api("GET", "users")["data"][0]
        self.configure(user_id=user["id"], login=user["login"])

    # ------------------------------------------------------ predicciones
    def create(self, title, outcomes, window=300):
        outcomes = [o[:25] for o in outcomes if o][:10]
        if len(outcomes) < 2:
            raise TwitchApiError("Hacen falta al menos 2 opciones")
        if not self.cfg["user_id"]:
            self._load_user()
        data = self._api("POST", "predictions", {
            "broadcaster_id": self.cfg["user_id"], "title": title[:45],
            "outcomes": [{"title": o} for o in outcomes],
            "prediction_window": int(max(30, min(1800, window)))})["data"][0]
        with self._lock:
            self.current = dict(id=data["id"], title=data["title"],
                                outcomes={o["title"]: o["id"] for o in data["outcomes"]})
        return self.current

    def end(self, winner_title=None):
        with self._lock:
            current = self.current
        if not current:
            return None
        body = {"broadcaster_id": self.cfg["user_id"], "id": current["id"]}
        if winner_title and winner_title in current["outcomes"]:
            body.update(status="RESOLVED", winning_outcome_id=current["outcomes"][winner_title])
        else:
            body.update(status="CANCELED")
        self._api("PATCH", "predictions", body)
        with self._lock:
            self.current = None
        return body["status"]

    def run_async(self, fn, *args):
        def work():
            try:
                fn(*args)
                self.error = ""
            except Exception as exc:
                self.error = str(exc)
                logger.warning(f"[Twitch] {exc}")
        threading.Thread(target=work, name="twitch-api", daemon=True).start()


def prediction_outcomes(standings, car_class, max_drivers=4):
    """Opciones de la prediccion: los primeros de la clase + 'Otro piloto'."""
    cars = []
    for car in standings or []:
        value = getattr(car, "car_class", "") or ""
        if str(getattr(value, "value", value)) == car_class:
            cars.append(car)
    cars.sort(key=lambda c: getattr(c, "position_in_class", 0) or 999)
    names = []
    for car in cars[:max_drivers]:
        name = car.driver_name.strip()[:25]
        if name and name not in names:
            names.append(name)
    if len(cars) > max_drivers:
        names.append("Otro piloto")
    return names
