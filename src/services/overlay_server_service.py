"""Overlay Server Service - HTTP server for overlays with rate limiting"""
import asyncio
import os
import posixpath
import threading
from http.server import ThreadingHTTPServer, HTTPServer, BaseHTTPRequestHandler
from copy import deepcopy
from typing import Optional, Dict, List, Tuple
from collections import defaultdict
from time import monotonic as time
from loguru import logger
import json
from urllib.parse import unquote, urlparse

from replays.replay_events_store import ReplayEventsStore
from services.lmu_client import LmuClient


class OverlayRequestHandler(BaseHTTPRequestHandler):
    """HTTP request handler for overlay data with rate limiting"""
    
    # Rate limiting - class variables shared across instances
    _rate_limit_store: Dict[str, List[float]] = defaultdict(list)
    _cache: Dict[str, Tuple[bytes, float]] = {}
    _cache_lock = threading.RLock()
    _cache_ttl: float = 0.5  # segundos
    # Risan Apps: todos los overlays de OBS llegan desde la misma IP (PC de streaming);
    # con 16 fuentes, 30 peticiones/s se quedaba corto.
    _rate_limit_per_second: int = 150
    
    @classmethod
    def _is_rate_limited(cls, client_ip: str) -> bool:
        """Check if client has exceeded rate limit"""
        with cls._cache_lock:
            now = time()
            window = 1.0  # 1 segundo
        
            # Limpiar entradas antiguas
            cls._rate_limit_store[client_ip] = [
                t for t in cls._rate_limit_store[client_ip] if now - t < window
            ]
        
            if len(cls._rate_limit_store[client_ip]) >= cls._rate_limit_per_second:
                return True
        
            cls._rate_limit_store[client_ip].append(now)

            if len(cls._rate_limit_store) > 256:
                for ip in list(cls._rate_limit_store):
                    cls._rate_limit_store[ip] = [
                        t for t in cls._rate_limit_store[ip] if now - t < window
                    ]
                    if not cls._rate_limit_store[ip]:
                        del cls._rate_limit_store[ip]

            return False
    
    def _allowed_origin(self) -> Optional[str]:
        """Only allow same-host origins (localhost) to read overlay data."""
        origin = self.headers.get("Origin")
        if not origin:
            return None
        try:
            hostname = urlparse(origin).hostname or ""
        except Exception:
            return None
        if hostname in ("localhost", "127.0.0.1", "::1"):
            return origin
        return None
    
    @classmethod
    def _get_cached(cls, key: str) -> Optional[bytes]:
        """Get cached response."""
        with cls._cache_lock:
            entry = cls._cache.get(key)
            if entry is not None:
                data, timestamp = entry
                if time() - timestamp < cls._cache_ttl:
                    return data
                cls._cache.pop(key, None)
        return None

    @classmethod
    def _set_cached(cls, key: str, data: bytes):
        with cls._cache_lock:
            cls._cache[key] = (data, time())

    @classmethod
    def invalidate_cache(cls, key: str = None):
        with cls._cache_lock:
            if key:
                cls._cache.pop(key, None)
            else:
                cls._cache.clear()

    def do_GET(self):
        """Handle GET requests with rate limiting"""
        client_ip = self.client_address[0]

        # Rate limiting check
        if self._is_rate_limited(client_ip):
            self.send_response(429)
            self.send_header('Content-Type', 'text/plain')
            self.send_header('Retry-After', '1')
            self.end_headers()
            self.wfile.write(b"Rate limit exceeded. Max 30 requests per second.")
            return

        path = self.path.split('?')[0]

        if path == '/health':
            self._send_text("OK", 200)
            return

        if path.startswith('/control/'):
            self._handle_control(path[len('/control/'):])
            return

        if path == '/api/narrator/v1':
            # This route must never expose the sporting feed off the local PC.
            provider = getattr(self.server, 'narrator_provider', None)
            if client_ip != '127.0.0.1' or provider is None:
                self._send_text("Not Found", 404)
                return
            try:
                payload = json.dumps(provider(), allow_nan=False).encode('utf-8')
            except Exception:
                self._send_text("Narrator data unavailable", 503)
                return
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return

        if path.startswith('/api/'):
            cache_key = path

            # Keep snapshot selection and cache population atomic with updates.
            with self._cache_lock:
                cached = self._get_cached(cache_key)
                # The UI normally publishes once per second. A stalled producer
                # must not leave LIVE or REPLAY on screen indefinitely.
                if (path == '/api/session' and 'broadcast_status' in self.server.session_data
                        and time() - self.server.session_updated_at > 3.0):
                    cached = b'{"broadcast_status":"waiting"}'
                if cached is None:
                    endpoints = {
                        '/api/standings': 'standings_data',
                        '/api/session': 'session_data',
                        '/api/focused': 'focused_car_data',
                        '/api/events': 'events_data',
                        '/api/extras': 'extras_data',
                        '/api/hidden': 'hidden_data',
                    }
                    attribute = endpoints.get(path)
                    if attribute is not None:
                        data = getattr(self.server, attribute)
                        try:
                            cached = json.dumps(data if data is not None else {}, default=str).encode('utf-8')
                        except (TypeError, ValueError, RecursionError) as exc:
                            logger.error(f'[OverlayServer] JSON serialization failed: {exc}')
                            cached = b'{}'
                        else:
                            self._set_cached(cache_key, cached)
            if cached is None:
                self._send_text("Not Found", 404)
                return
            self._send_json(cached)
            return

        # Serve static overlay pages (HTML/CSS/JS) from the overlays_web folder
        self._serve_static(unquote(path))

    def _handle_control(self, name):
        """Ordenes del Stream Deck; requieren la clave ?k= (ver remote_control.py)."""
        handler = getattr(self.server, 'control_handler', None)
        if handler is None:
            self._send_text("Control remoto no disponible", 503)
            return
        from urllib.parse import parse_qs
        query = parse_qs(urlparse(self.path).query)
        token = (query.get('k') or [''])[0]
        status, message = handler(unquote(name).strip('/').lower(), token)
        self._send_text(message, status)

    def do_POST(self):
        path = self.path.split('?')[0]
        if path.startswith('/control/') and not self._is_rate_limited(self.client_address[0]):
            length = int(self.headers.get('Content-Length') or 0)
            if 0 < length <= 4096:
                self.rfile.read(length)
            self._handle_control(path[len('/control/'):])
            return
        self._send_text("Not Found", 404)

    def _serve_static(self, path):
        """Serve a static file from the web overlays directory (no path traversal)."""
        web_dir = getattr(self.server, 'web_dir', None)
        if not web_dir:
            self._send_text("Not Found", 404)
            return

        if path == '/' or path == '':
            path = '/index.html'

        relative = path.lstrip('/').replace('\\', '/')

        # Reject null bytes and drive-letter/absolute-style paths outright.
        if '\x00' in relative or ':' in relative:
            self._send_text("Forbidden", 403)
            return

        safe = posixpath.normpath(relative)
        if safe == '.':
            safe = 'index.html'
        if safe.startswith('..') or safe.startswith('/') or '..' in safe.split('/'):
            self._send_text("Forbidden", 403)
            return

        file_path = os.path.normpath(os.path.join(web_dir, safe.replace('/', os.sep)))

        # Defense in depth: the resolved path must live under web_dir.
        try:
            if os.path.commonpath([file_path, web_dir]) != os.path.normpath(web_dir):
                self._send_text("Forbidden", 403)
                return
        except ValueError:
            self._send_text("Forbidden", 403)
            return

        if not os.path.isfile(file_path):
            self._send_text("Not Found", 404)
            return

        ext = os.path.splitext(file_path)[1].lower()
        mime = {
            '.html': 'text/html; charset=utf-8',
            '.css': 'text/css; charset=utf-8',
            '.js': 'text/javascript; charset=utf-8',
            '.json': 'application/json',
            '.svg': 'image/svg+xml',
            '.png': 'image/png',
            '.ico': 'image/x-icon',
        }.get(ext, 'application/octet-stream')

        try:
            with open(file_path, 'rb') as f:
                content = f.read()
        except OSError:
            self._send_text("Not Found", 404)
            return

        self.send_response(200)
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control', 'no-cache')
        origin = self._allowed_origin()
        if origin:
            self.send_header('Access-Control-Allow-Origin', origin)
        self.end_headers()
        self.wfile.write(content)
    
    def _send_json(self, data):
        """Send JSON response"""
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        origin = self._allowed_origin()
        if origin:
            self.send_header('Access-Control-Allow-Origin', origin)
        self.end_headers()
        try:
            self.wfile.write(data if isinstance(data, bytes) else json.dumps(data, default=str).encode())
        except Exception as e:
            logger.error(f"[OverlayServer] JSON serialization error: {e}")
            self.wfile.write(b'{}')
    
    def _send_text(self, text: str, status: int):
        """Send text response"""
        self.send_response(status)
        self.send_header('Content-Type', 'text/plain')
        self.end_headers()
        self.wfile.write(text.encode())
    
    def log_message(self, format, *args):
        """Suppress default logging"""
        pass


class OverlayServerService:
    """HTTP server for providing overlay data with rate limiting"""
    
    def __init__(self, port: int = 8081, events_store: Optional[ReplayEventsStore] = None, client: Optional[LmuClient] = None, web_dir: Optional[str] = None, host: str = "127.0.0.1"):
        # Each service owns its cache and request accounting.
        self._handler = type('InstanceOverlayHandler', (OverlayRequestHandler,), {
            '_cache': {}, '_rate_limit_store': defaultdict(list),
            '_cache_lock': threading.RLock(),
        })
        self._port = port
        self._host = host
        self._events_store = events_store
        self._client = client
        self._server: Optional[HTTPServer] = None
        self._thread: Optional[threading.Thread] = None

        if web_dir is None:
            web_dir = os.path.normpath(
                os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'overlays_web')
            )
        self._web_dir = web_dir

        # Data cache
        self._standings_data = {}
        self._session_data = {}
        self._session_updated_at = 0.0
        self._focused_car_data = {}
        self._events_data = []
        self._extras_data = {}
        # Risan Apps: modo piloto + "boot" para que OBS recargue los overlays
        # solos cuando el programa se reinicia o se actualiza.
        self._boot = os.urandom(6).hex()
        self._hidden_data = {"hidden": False, "boot": self._boot}
        self.narrator_provider = None
        self.control_handler = None
    
    def start(self):
        """Start the overlay server"""
        if self._server:
            return
        
        self._handler.invalidate_cache()
        # Create server with custom handler
        self._server = ThreadingHTTPServer((self._host, self._port), self._handler)
        self._server.standings_data = self._standings_data
        self._server.session_data = self._session_data
        self._server.session_updated_at = self._session_updated_at
        self._server.focused_car_data = self._focused_car_data
        self._server.events_data = self._events_data
        self._server.extras_data = self._extras_data
        self._server.hidden_data = self._hidden_data
        self._server.web_dir = self._web_dir
        self._server.narrator_provider = self.narrator_provider
        self._server.control_handler = self.control_handler
        
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        
        logger.info(f"[OverlayServer] Started on {self._host}:{self._port} with rate limiting")
    
    def stop(self):
        """Stop the overlay server"""
        if self._server:
            self._server.shutdown()
            if self._thread is not None:
                self._thread.join(timeout=2)
            self._thread = None
            self._server.server_close()
            self._server = None
            logger.info("[OverlayServer] Stopped")
    
    def update_standings(self, data: dict):
        """Update standings data and invalidate cache"""
        with self._handler._cache_lock:
            if self._standings_data == data:
                return
            data = deepcopy(data)
            self._standings_data = data
            if self._server is not None:
                self._server.standings_data = data
            self._handler.invalidate_cache("/api/standings")
    
    def update_session(self, data: dict):
        """Update session data and invalidate cache"""
        with self._handler._cache_lock:
            self._session_updated_at = time()
            if self._server is not None:
                self._server.session_updated_at = self._session_updated_at
            if self._session_data == data:
                return
            data = deepcopy(data)
            self._session_data = data
            if self._server is not None:
                self._server.session_data = data
            self._handler.invalidate_cache("/api/session")
    
    def update_focused_car(self, data: dict):
        """Update focused car data and invalidate cache"""
        with self._handler._cache_lock:
            if self._focused_car_data == data:
                return
            data = deepcopy(data)
            self._focused_car_data = data
            if self._server is not None:
                self._server.focused_car_data = data
            self._handler.invalidate_cache("/api/focused")
    
    def update_events(self, data: list):
        """Update events data and invalidate cache"""
        with self._handler._cache_lock:
            if self._events_data == data:
                return
            data = deepcopy(data)
            self._events_data = data
            if self._server is not None:
                self._server.events_data = data
            self._handler.invalidate_cache("/api/events")
    
    def set_hidden(self, hidden: bool):
        """Modo piloto: los overlays se ocultan en OBS (siguen cargados)."""
        with self._handler._cache_lock:
            self._hidden_data = {"hidden": bool(hidden), "boot": self._boot}
            if self._server is not None:
                self._server.hidden_data = self._hidden_data
            self._handler.invalidate_cache("/api/hidden")

    def update_extras(self, data: dict):
        """Datos de los overlays Risan (duelo, vuelta rapida, boxes, repeticion)."""
        with self._handler._cache_lock:
            if self._extras_data == data:
                return
            data = deepcopy(data)
            self._extras_data = data
            if self._server is not None:
                self._server.extras_data = data
            self._handler.invalidate_cache("/api/extras")

    def get_cache_stats(self) -> dict:
        """Get cache statistics"""
        return {
            'cache_size': len(self._handler._cache),
            'rate_limit_store_size': len(self._handler._rate_limit_store)
        }
    
    @property
    def port(self) -> int:
        return self._port
    
    @property
    def is_running(self) -> bool:
        return self._server is not None
