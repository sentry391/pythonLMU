"""Local, read-only LMU incident discovery. No account or game commands."""
import argparse
import asyncio
import hashlib
import json
import time
from collections import Counter
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.error import HTTPError

BASE = "http://127.0.0.1:6397"
WORDS = ("incident", "contact", "collision", "penalt", "racecontrol", "event")
MAX_BODY = 2 * 1024 * 1024
MAX_RECORDS = 3000

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def get(opener, path):
    try:
        with opener.open(BASE + path, timeout=1.5) as response:
            raw = response.read(MAX_BODY + 1)
            if len(raw) > MAX_BODY:
                return {"status": response.code, "truncated": True}
            try:
                return {"status": response.code, "data": json.loads(raw)}
            except ValueError:
                return {"status": response.code, "non_json": True}
    except HTTPError as exc:
        return {"status": exc.code}
    except Exception as exc:
        return {"error": type(exc).__name__}

def relevant(text):
    return any(word in text.lower() for word in WORDS)

def clean(value):
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()
                if not any(w in k.lower() for w in ("token", "password", "authorization", "cookie", "credential", "steamid", "email", "apikey", "secret"))}
    if isinstance(value, list):
        return [clean(v) for v in value]
    return value

def discover(opener):
    attempts = {}
    for path in ("/swagger/v1/swagger.json", "/swagger/swagger.json", "/openapi.json"):
        result = get(opener, path)
        attempts[path] = {k:v for k,v in result.items() if k != "data"}
        doc = result.get("data")
        if isinstance(doc, dict) and isinstance(doc.get("paths"), dict):
            routes = []
            for route, operations in doc["paths"].items():
                if not isinstance(operations, dict):
                    continue
                op = operations.get("get")
                if isinstance(op, dict) and relevant(route + " " + str(op.get("summary", ""))):
                    routes.append({"path": route, "summary": op.get("summary", ""),
                                   "parameters": clean(operations.get("parameters", []) + op.get("parameters", []))})
            return attempts, routes
    return attempts, []

def safe_route(path):
    # No parameter substitution or control/account routes.
    return (path.startswith("/rest/") and not any(x in path for x in ("{", "}", "?", "#", "..", "\\"))
            and not any(x in path.lower() for x in ("token", "auth", "account", "login", "command", "reset", "delete", "clear", "toggle", "set", "submit", "register", "download")))

async def capture(args, output):
    opener = build_opener(ProxyHandler({}), NoRedirect())
    attempts, routes = await asyncio.to_thread(discover, opener)
    output["swagger_attempts"] = attempts
    output["discovered_routes"] = routes
    paths = [r["path"] for r in routes if safe_route(r["path"])][:12]
    output["polled_routes"] = paths
    output["rest"] = []
    output["websocket"] = []
    output["ws_types"] = {}
    deadline = time.monotonic() + args.minutes * 60
    start = time.monotonic()
    def elapsed():
        return round(time.monotonic() - start, 3)
    async def rest():
        previous = {}
        while time.monotonic() < deadline:
            for path in paths:
                if time.monotonic() >= deadline:
                    break
                record = clean(await asyncio.to_thread(get, opener, path))
                digest = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
                if previous.get(path) != digest and len(output["rest"]) < MAX_RECORDS:
                    previous[path] = digest
                    output["rest"].append({"elapsed_s": elapsed(), "path": path, **record})
            await asyncio.sleep(3)
    async def ws():
        try:
            import websockets
        except ImportError:
            output["ws_error"] = "websockets not installed; use PythonLMU environment"
            return
        counts = Counter()
        try:
            async with websockets.connect("ws://127.0.0.1:6398", open_timeout=3,
                                          close_timeout=1, max_size=MAX_BODY) as socket:
                while time.monotonic() < deadline:
                    try:
                        message = await asyncio.wait_for(socket.recv(), timeout=1)
                    except asyncio.TimeoutError:
                        continue
                    try:
                        data = json.loads(message)
                    except (ValueError, UnicodeError):
                        counts["non_json"] += 1
                        continue
                    kind = str(data.get("type", "unknown"))[:150] if isinstance(data, dict) else "array"
                    counts[kind] += 1
                    if relevant(kind) and len(output["websocket"]) < MAX_RECORDS:
                        output["websocket"].append({"elapsed_s": elapsed(), "message": clean(data)})
        except Exception as exc:
            output["ws_error"] = type(exc).__name__
        finally:
            output["ws_types"] = dict(counts)
    print("Capturando incidentes. Ctrl+C para terminar y guardar.", flush=True)
    await asyncio.gather(rest(), ws())

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minutes", type=int, default=15, choices=range(1,61), metavar="1-60")
    args = parser.parse_args()
    output = {"schema": "lmu-native-incident-probe-v1"}
    directory = Path("logs")
    directory.mkdir(exist_ok=True)
    path = directory / "native_incidents.json"
    try:
        asyncio.run(capture(args, output))
    except KeyboardInterrupt:
        pass
    finally:
        path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
        print("Guardado:", path.resolve(), flush=True)

if __name__ == "__main__":
    main()
