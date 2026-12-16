import hashlib
import json
import threading
from urllib.request import urlopen
from narrador_lmu import narrador


def test_overlay_revision_matches_bundled_document():
    revision, body = narrador.overlay_document()
    original = (narrador.ROOT / 'banner.html').read_bytes()
    assert revision == hashlib.sha256(original).hexdigest()[:12]
    assert b'__OVERLAY_REVISION__' not in body
    assert ('/overlay?v=' + revision).encode() in body
    assert narrador.overlay_document() == (revision, body)


def test_overlay_and_state_share_revision():
    server = narrador.ThreadingHTTPServer(('127.0.0.1', 0), narrador.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = 'http://127.0.0.1:' + str(server.server_port)
    try:
        with urlopen(base + '/api/state', timeout=5) as response:
            state = json.load(response)
            assert response.headers['Cache-Control'] == 'no-store'
        revision = state['overlay_revision']
        with urlopen(base + '/overlay?v=' + revision, timeout=5) as response:
            assert response.headers['Cache-Control'] == 'no-store'
            assert response.read() == narrador.overlay_document()[1]
        assert revision == narrador.overlay_document()[0]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
