"""Aviso de versión nueva de pythonLMU - Risan Apps.

Al abrir el programa mira, una sola vez y en segundo plano, el último cambio
publicado por el autor de pythonLMU en GitHub. Si es más nuevo que la versión
en la que se basa esta versión Risan, el panel lo avisa. No descarga ni
instala nada: solo avisa. Sin internet, no pasa nada.
"""
import json
import threading
import urllib.request
from datetime import datetime

from loguru import logger

REPO = "sentry391/pythonLMU"
BRANCH = "main"
# Version de pythonLMU en la que se basa esta version Risan Apps.
BASE_COMMIT = "0998d2f70dd01b6a3f03370fc29b3d27dc1740b8"
BASE_DATE = "2026-12-19T16:29:43Z"
API_URL = f"https://api.github.com/repos/{REPO}/commits/{BRANCH}"
PAGE_URL = f"https://github.com/{REPO}/commits/{BRANCH}"


def _parse_date(text):
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None


class UpdateCheck:
    def __init__(self, api_url=API_URL, base_commit=BASE_COMMIT, base_date=BASE_DATE):
        self.api_url = api_url
        self.base_commit = base_commit
        self.base_date = _parse_date(base_date)
        self.available = False
        self.title = ""
        self.date = ""
        self.status = "sin comprobar"
        self.page_url = PAGE_URL
        self._thread = None

    def start(self):
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self.check, name="update-check", daemon=True)
            self._thread.start()

    def check(self):
        self.status = "comprobando..."
        try:
            request = urllib.request.Request(self.api_url, headers={
                "Accept": "application/vnd.github+json", "User-Agent": "RISAN-LMU-Director"})
            with urllib.request.urlopen(request, timeout=8) as response:
                data = json.loads(response.read().decode("utf-8"))
            sha = str(data.get("sha") or "")
            commit = data.get("commit") or {}
            date = _parse_date(((commit.get("committer") or {}).get("date")) or "")
            message = str(commit.get("message") or "").strip().splitlines()
            newer = (bool(sha) and not sha.startswith(self.base_commit[:7])
                     and (date is None or self.base_date is None or date > self.base_date))
            self.available = newer
            self.title = message[0][:120] if message else ""
            self.date = date.astimezone().strftime("%d/%m/%Y %H:%M") if date else ""
            self.status = "hay una versión nueva" if newer else "estás al día"
        except Exception as exc:  # sin internet, GitHub caido, limite de peticiones...
            self.status = "no se pudo comprobar (¿sin internet?)"
            logger.info(f"[Update] Comprobacion de version: {exc}")
