"""Optional race commentary from facts already verified by the sporting trackers."""
from .pace_news import PaceNews
from .secondary_news import class_gap, gap_text
from .sporting_memory import identity


def camera_notes(car, group, active, memory, pace, pits, summaries):
    """Stable fact keys deliberately omit continuously changing intervals."""
    if not PaceNews.eligible(car, active):
        return
    name, cls, rank = car['name'], car['cls'], car['rank']
    for event in pace:
        if event['subject'] is not car:
            continue
        rival = event['rival']
        other = rival['name']
        if event['kind'] == 'pace':
            closing = next((e for e in pace if e['kind'] == 'closing' and e['subject'] is car
                            and e['rival'] is rival), None)
            if (closing and 1.2 < closing['gap'] <= 4 and .30 <= event['value'] <= 2
                    and closing['gap'] - 3*event['value'] < 1):
                gap = gap_text(closing['gap'])
                yield (('pace', identity(rival)),
                       (f'{name} ha sido más rápido que {other} tres vueltas seguidas. '
                        f'La diferencia baja a {gap}. A este ritmo podría situarse a menos '
                        'de un segundo en las próximas tres vueltas.',),
                       f'{name} has been faster for three laps. At this pace the gap to {other} '
                       'could drop below one second within three laps.')
                continue
            value = gap_text(event['value'])
            yield (('pace', identity(rival)),
                   (f'{name} ha rodado más rápido que {other} en las tres últimas vueltas. La mediana de la ventaja es de {value} por vuelta.',
                    f'{name} ha marcado mejor tiempo que {other} tres vueltas seguidas. La diferencia mediana es de {value}.'),
                   f'{name} has been quicker than {other} over the last three laps. The median advantage is {value} per lap.')
        elif event['kind'] == 'closing' and event['value'] >= .75:
            delta, gap = gap_text(event['value']), gap_text(event['gap'])
            yield (('closing', identity(rival)),
                   (f'{name} le ha recortado {delta} a {other} en {event["seconds"]} segundos. Ahora les separan {gap}.',
                    f'Cada vez más cerca. En {event["seconds"]} segundos, {name} ha reducido en {delta} la distancia con {other}.'),
                   f'{name} has gained {delta} on {other} in {event["seconds"]} seconds. The gap is now {gap}.')
    gain = memory.get(identity(car))
    if gain:
        yield (('gain', gain['initial'], rank),
               (f'Desde que seguimos la carrera, {name} ha pasado del puesto {gain["initial"]} al {rank} en {cls}.',
                f'{name} ha ganado {gain["gain"]} posiciones desde el inicio del seguimiento. Ahora ocupa la plaza {rank} de {cls}.'),
               f'Since we started tracking the race, {name} has moved from position {gain["initial"]} to position {rank} in {cls}.')
    for event in pits:
        if event['subject'] is car and event['kind'] == 'stint' and event['laps'] >= 3:
            laps = event['laps']
            yield (('stint', laps // 5),
                   (f'{name} lleva {laps} vueltas completas desde su última salida de boxes. Marcha en la posición {rank} de {cls}.',
                    f'Ya son {laps} vueltas completas para {name} en este relevo. Ocupa el puesto {rank} en {cls}.'),
                   f'{name} has completed {laps} full laps since leaving the pits and runs in position {rank} in {cls}.')
    for event in summaries:
        if event['subject'] is car and event['kind'] == 'lead_tenure' and event['value'] >= 120:
            minutes = event['value'] // 60
            yield (('lead', minutes // 5),
                   (f'{name} lleva al menos {minutes} minutos al frente de {cls}.',
                    f'En {cls}, {name} ha mantenido el liderato durante los últimos {minutes} minutos.'),
                   f'{name} has led {cls} for at least {minutes} minutes.')
    if len(group) < 2:
        return
    # Compare only adjacent class rivals with a validated same-lap interval.
    front, rear = group[:2] if rank == 1 else group[rank-2:rank]
    rival = rear if rank == 1 else front
    if not PaceNews.eligible(rival, active):
        return
    gap = class_gap(front, rear)
    if gap is None or not 1.2 < gap <= 6:
        return
    value = gap_text(gap)
    other = rival['name']
    if rank == 1:
        yield (('margin', identity(rival)),
               (f'{name} lidera {cls} con {value} de ventaja sobre {other}.',
                f'Así está la cabeza de {cls}. Lidera {name} y a {value} rueda {other}.'),
               f'{name} leads {cls} by {value} over {other}.')
    else:
        yield (('target', identity(rival)),
               (f'{name} rueda a {value} de {other}, que ocupa la posición {rank-1} en {cls}.',
                f'La siguiente referencia para {name} es {other}. Les separan {value}.',
                f'En {cls}, {other} tiene un margen de {value} sobre {name}.',
                f'{name} ocupa la posición {rank} en {cls}. Por delante, a {value}, está {other}.'),
               f'{other} is {value} ahead of {name} in position {rank-1} in {cls}.')


class QuietCommentary:
    """A pause permits a new fact. No periodic announcement or backlog."""
    MIN_QUIET = 45
    DRIVER_BREAK = 120
    INTERVAL_BREAK = 150

    def __init__(self):
        self.reset()

    def reset(self):
        self.last = {}
        self.facts = set()
        self.counts = {}
        self.last_interval = self.last_extra = -1e9
        self.topics, self.told = {}, {}
        self.previous, self.present = set(), set()
        self.advancing = False
        self.shot = self.sample = self.session = None

    def observe(self, session, data):
        if session != self.session:
            self.reset()
            self.session = session
        shot, sample = data.get('_shot'), data.get('_sample')
        stable = (shot is not None and shot == self.shot and sample is not None
                  and self.sample is not None and 0 < sample - self.sample <= 6)
        self.advancing = (sample is not None and self.sample is not None and 0 < sample-self.sample <= 6)
        self.previous = self.present
        self.present = {(None if n.general else shot, n.kind, n.fact) for n in data.get('_commentary', ())}
        self.shot, self.sample = shot, sample
        return stable

    def offer(self, data, queue, now, render):
        notes = data.get('_notes')
        if not notes or queue.quiet_seconds() < self.MIN_QUIET:
            return False
        if now - self.last.get(self.shot, -1e9) < self.DRIVER_BREAK:
            return False
        for fact, es, en in notes:
            key = (self.shot, fact)
            if key in self.facts:
                continue
            kind = fact[0]
            interval = kind in ('target', 'margin')
            if interval and now - self.last_interval < self.INTERVAL_BREAK:
                continue
            count = self.counts.get(kind, 0)
            line = en if data.get('lang') == 'en' else es[count % len(es)]
            if queue.submit('camera-' + repr(key), render(line), priority=15, ttl=5):
                self.last[self.shot] = now
                self.facts.add(key)
                self.counts[kind] = count + 1
                if interval:
                    self.last_interval = now
                return True
            return False
        return False

    def offer_more(self, data, queue, now, render, stable):
        """One confirmed fact, with no backlog. Urgent news keeps the normal voice path."""
        if not self.advancing or data.get('lang') == 'en':
            return False
        for note in data.get('_commentary', ()):
            if not note.general and (not stable or data.get('scope') != 'focus'):
                continue
            subject = None if note.general else self.shot
            key = (subject, note.kind, note.fact)
            if key not in self.previous or key in self.told:
                continue
            meteorology = note.kind in ('weather', 'patches', 'temperature', 'wet')
            if meteorology and now-self.topics.get('conditions', -1e9) < 120:
                continue
            if now-self.topics.get(note.kind, -1e9) < note.cooldown:
                continue
            if not note.general and note.pause >= 20 and now-self.last.get(subject, -1e9) < 48:
                continue
            if queue.quiet_seconds() < note.pause or now-self.last_extra < note.pause:
                continue
            count = self.counts.get(note.kind, 0)
            line = render(note.lines[count % len(note.lines)])
            if not queue.submit('detail-' + repr(key), line, priority=15, ttl=5):
                return False
            if meteorology:
                self.topics['conditions'] = now
            self.told[key] = now
            if len(self.told) > 1024:
                self.told.pop(next(iter(self.told)))
            self.last_extra = self.topics[note.kind] = now
            if not note.general:
                self.last[subject] = now
            self.counts[note.kind] = count + 1
            return True
        return False
