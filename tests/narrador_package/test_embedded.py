import threading
from unittest.mock import patch
from narrador_lmu import narrador
from narrador_lmu.embedded import EmbeddedNarrator


def test_provider_mode_uses_no_network():
    stop = threading.Event()
    def provider():
        stop.set()
        return {'schema':'narrador.lmu.v1','status':'replay','instance':'test',
                'replay':{'kind':'incident','driver_name':'Driver','age_s':0,
                          'severity':'SEVERE','event_time':100}}
    with patch.object(narrador,'read_bridge',side_effect=AssertionError('HTTP bridge')), \
         patch.object(narrador,'fetch',side_effect=AssertionError('direct REST')):
        narrador.poll(False,stop,provider=provider)
    assert narrador.STATE['status']=='replay'


def test_embedded_start_stop_and_restart(tmp_path):
    runtime=EmbeddedNarrator(lambda: {'status':'waiting'},tmp_path/'settings.json')
    try:
        runtime.start()
        assert runtime.server.source_mode=='embedded'
        runtime.start()
    finally:
        runtime.stop()
    assert runtime.server is None
    runtime.start()
    runtime.stop()
