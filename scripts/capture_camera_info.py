"""Read-only LMU camera diagnostics. Standard library only."""
import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.error import HTTPError

URL = "http://localhost:6397/rest/replay/CameraController/getCameraInfo"
MAX_BYTES = 262144


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def sample(opener):
    record = {"utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds")}
    start = time.monotonic()
    try:
        try:
            response = opener.open(URL, timeout=1.5)
        except HTTPError as exc:
            response = exc
        with response:
            record["status"] = response.code
            raw = response.read(MAX_BYTES + 1)
        record["truncated"] = len(raw) > MAX_BYTES
        body = raw[:MAX_BYTES].decode("utf-8", errors="replace")
        record["body"] = body
        try:
            record["json"] = json.loads(body)
        except ValueError:
            pass
    except Exception as exc:
        record["error"] = f"{type(exc).__name__}: {exc}"
    record["latency_ms"] = round((time.monotonic() - start) * 1000, 1)
    return record


def main():
    parser = argparse.ArgumentParser(description="Diagnostico de camaras LMU (solo lectura)")
    parser.add_argument("--interval", type=float, default=1.0, choices=(0.5, 1.0, 2.0, 5.0))
    parser.add_argument("--minutes", type=int, default=30)
    parser.add_argument("--output", type=Path, default=Path("logs"))
    args = parser.parse_args()
    if not 1 <= args.minutes <= 240:
        parser.error("--minutes debe estar entre 1 y 240")
    args.output.mkdir(parents=True, exist_ok=True)
    name = datetime.now().strftime("camera_info_%Y%m%d_%H%M%S_%f.jsonl")
    path = args.output / name
    opener = build_opener(ProxyHandler({}), NoRedirect())
    print(f"Guardando: {path.resolve()}", flush=True)
    print(f"Duracion maxima: {args.minutes} minutos. Ctrl+C para terminar.", flush=True)
    start = time.monotonic()
    count = errors = 0
    try:
        with path.open("x", encoding="utf-8", buffering=1) as out:
            out.write(json.dumps({"kind": "start", "url": URL, "interval_s": args.interval,
                                  "utc": datetime.now(timezone.utc).isoformat()}) + "\n")
            while time.monotonic() - start < args.minutes * 60:
                tick = time.monotonic()
                record = sample(opener)
                count += 1
                record.update(kind="sample", seq=count, elapsed_s=round(tick - start, 3))
                failed = "error" in record or record.get("status") != 200 or "json" not in record
                errors += int(failed)
                out.write(json.dumps(record, ensure_ascii=False) + "\n")
                if count == 1 or count % 30 == 0:
                    print(f"Muestras: {count}; fallos/no JSON: {errors}", flush=True)
                delay = max(0.0, args.interval - (time.monotonic() - tick))
                if failed:
                    delay = max(delay, 1.0)
                time.sleep(min(delay, max(0.0, args.minutes * 60 - (time.monotonic() - start))))
    except KeyboardInterrupt:
        pass
    print(f"Fin. {count} muestras, {errors} fallos/no JSON. Archivo: {path.resolve()}")


if __name__ == "__main__":
    main()
