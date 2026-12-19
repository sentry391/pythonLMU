"""Explicit, local read-only connection to the PythonLMU v1 sporting feed."""
import json
import math
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class BridgeUnavailable(ValueError):
    def __init__(self, message, *, instance=None):
        super().__init__(message)
        self.instance = instance


OPENER = build_opener(ProxyHandler({}), NoRedirect())


def decode_snapshot(payload):
    if not isinstance(payload, dict) or payload.get('schema') != 'narrador.lmu.v1':
        raise BridgeUnavailable('Versión de interfaz incompatible')
    if payload.get('status') == 'replay':
        instance = payload.get('instance')
        replay = payload.get('replay')
        if not isinstance(instance, str) or not instance or len(instance) > 128 or not isinstance(replay, dict):
            raise BridgeUnavailable('Repetición inválida')
        age = replay.get('age_s')
        if (replay.get('kind') not in ('incident', 'manual', 'external')
                or type(age) not in (int, float) or not math.isfinite(age) or not 0 <= age <= 5):
            raise BridgeUnavailable('Repetición sin confirmar')
        return (instance, None), None, replay
    if payload.get('status') != 'live':
        instance = payload.get('instance')
        if (payload.get('status') in ('not_live', 'waiting')
                and isinstance(instance, str) and 0 < len(instance) <= 128):
            raise BridgeUnavailable('Directo no confirmado', instance=instance)
        raise BridgeUnavailable('Directo no confirmado')
    instance, generation, age = (payload.get(k) for k in ('instance', 'generation', 'age_s'))
    if (not isinstance(instance, str) or not instance or len(instance) > 128
            or type(generation) is not int or generation < 0
            or type(age) not in (int, float) or not math.isfinite(age) or not 0 <= age <= 3):
        raise BridgeUnavailable('Identidad o antigüedad inválida')
    session, standings = payload.get('session'), payload.get('standings')
    if not isinstance(session, dict) or not isinstance(standings, list) or not standings:
        raise BridgeUnavailable('Datos incompletos')
    session = dict(session)
    from .incident_news import validated_incidents
    session['_bridge_incidents'] = validated_incidents(payload.get('incidents'), session.get('currentEventTime'))
    return (instance, generation), session, standings


def read_bridge(port=8081):
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError('Puerto incorrecto')
    with OPENER.open(f'http://127.0.0.1:{port}/api/narrator/v1', timeout=2) as response:
        body = response.read(2_000_001)
    if len(body) > 2_000_000:
        raise BridgeUnavailable('Respuesta excesiva')
    return decode_snapshot(json.loads(body))
