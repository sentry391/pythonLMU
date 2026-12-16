"""Read only final published editorial stories, never raw simulator data."""
import hashlib
import json


PRIORITIES = {
    'INCIDENTE REGISTRADO': 100,
    'CAMBIO DE LIDERATO': 80,
    'CAMBIO DE POSICIÓN': 70,
    'EVOLUCIÓN TRAS INCIDENTE': 65,
    'BOXES TRAS INCIDENTE': 65,
    'REGRESO A PISTA TRAS INCIDENTE': 65,
    'MEJOR VUELTA DE CATEGORÍA': 60,
    'MEJORA EN CLASIFICACIÓN': 50,
    'MEJOR VUELTA PERSONAL': 40,
    'PRIMER TIEMPO REGISTRADO': 30,
    'ESTRATEGIA ENERGÉTICA': 30,
}


class VoiceEditorial:
    """Optional adapter. A session or replay transition cancels old speech."""
    def __init__(self, queue):
        self.queue = queue
        self.context = None

    def observe(self, identity, data):
        if not isinstance(data, dict):
            self.reset()
            return False
        status = data.get('status')
        if status not in ('live', 'replay'):
            self.reset()
            return False
        context = (identity, status)
        if context != self.context:
            self.queue.clear()
            self.context = context
        text = data.get('story')
        if not isinstance(text, str) or not text.strip():
            self.queue.retain_pending(None)
            return False
        title = data.get('title')
        if status == 'replay':
            priority = 100
        else:
            priority = PRIORITIES.get(title)
            # Do not vocalize constantly changing generic telemetry.
            if priority is None:
                self.queue.retain_pending(None)
                return False
        signature = (status, title, data.get('name'), data.get('category'),
                     data.get('incident_id'), data.get('metric'), data.get('replay_kind'))
        key = hashlib.sha256(json.dumps(signature, ensure_ascii=False).encode('utf-8')).hexdigest()
        self.queue.retain_pending(key)
        return self.queue.submit(key, text, priority=priority, ttl=12)

    def reset(self):
        if self.context is not None:
            self.queue.clear()
        self.context = None
