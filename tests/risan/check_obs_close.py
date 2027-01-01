"""Mensaje claro cuando OBS rechaza la contraseña (cierre 4009)."""
import sys, types, socket, struct, threading, base64, hashlib, re
sys.path.insert(0, sys.argv[1])
lg = types.ModuleType("loguru")
class _L:
    def __getattr__(s, n): return lambda *a, **k: None
lg.logger = _L(); sys.modules["loguru"] = lg
from services import obs_control as oc
srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1); port = srv.getsockname()[1]
def serve():
    c, _ = srv.accept(); req = c.recv(4096).decode()
    key = re.search(r"Sec-WebSocket-Key: (\S+)", req).group(1)
    acc = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
    c.sendall(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {acc}\r\n\r\n".encode())
    payload = struct.pack("!H", 4009) + b"Authentication failed."
    c.sendall(bytes([0x88, len(payload)]) + payload); c.close()
threading.Thread(target=serve, daemon=True).start()
ws = oc._WebSocket("127.0.0.1", port)
try:
    ws.recv_json(); raise SystemExit("no se cerro")
except ConnectionError as e:
    print("mensaje:", e); assert "Contraseña de OBS incorrecta" in str(e)
print("OK cierre de OBS")
