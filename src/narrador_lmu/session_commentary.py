"""Short, optional spoken facts from the same live frame as the overlay."""
from dataclasses import dataclass
import re

from .driver_status import terminal_status
from .pace_news import PaceNews
from .pit_news import PitNews
from .resources import resource_fraction
from .secondary_news import numeric, class_gap
from .sporting_memory import identity, valid_lap
from .timed_news import fmt_lap
from .tyre_pace import TyrePace, tyre_family


@dataclass(frozen=True)
class Note:
    kind: str
    fact: tuple
    lines: tuple
    pause: int = 30         # silence after the last audio, not a periodic timer
    cooldown: int = 90      # global spacing for this topic
    general: bool = False   # can be said without an identified camera target


def positive(value, limit=1800):
    return numeric(value) and 0 < value < limit


def status(car):
    return str(car.get('finishStatus') or '').strip().casefold().removeprefix('fstat_')


def driver(car):
    return re.sub(r'#\d+$', '', car['name']).strip()


def compound(car):
    front, rear = car.get('frontCompound'), car.get('rearCompound')
    value = front if front and front == rear else car.get('tyreCompound')
    if not isinstance(value, str):
        return ''
    return {'soft': 'blandos', 'medium': 'medios', 'hard': 'duros',
            'wet': 'de lluvia', 'wets': 'de lluvia', 'rain': 'de lluvia',
            'intermediate': 'intermedios', 'slick': 'lisos', 'slicks': 'lisos'}.get(value.strip().lower(), '')


def neutralisation(session):
    flag = re.sub('[^a-z0-9]', '', str(session.get('yellowFlagState', '')).lower())
    if flag in ('safetycar', 'safetycardeployed', 'sc'):
        return 'safety'
    if flag in ('fullcourseyellow', 'fcy'):
        return 'fcy'
    if session.get('gamePhase') == 6 or flag in ('yellow', 'yellowflag'):
        return 'yellow'
    if session.get('gamePhase') == 5 and flag in ('none', '0', ''):
        return 'green'
    return ''


def best_of(group):
    times = [c.get('bestLapTime') for c in group]
    if not all(numeric(t) and 0 <= t < 1800 for t in times):
        return None
    valid = [t for t in times if t > 0]
    if not valid or times.count(min(valid)) != 1:
        return None
    return group[times.index(min(valid))]


def remaining(session):
    seconds = session.get('remaining')
    if not positive(seconds, 48*3600):
        end = session.get('endEventTime')
        seconds = end - session['currentEventTime'] if numeric(end) else None
    return seconds if positive(seconds, 48*3600) else None


class SessionCommentary:
    """Track changes on advancing frames. Never infer events across a replay or a gap."""
    def __init__(self):
        self.pits = PitNews()
        self.pace = PaceNews()
        self.tyres = TyrePace()
        self.reset()

    def reset(self):
        self.key = self.last = self.start = None
        self.changes = {}
        self.pit_candidate = self.pit_headline = None
        self.timed_pits = ()
        self.pits.reset()
        self.pace.reset()
        self.tyres.reset()

    def change(self, key, value, now, lifetime=18):
        # A new observation must persist. Missing data breaks continuity.
        if value is None:
            self.changes.pop(key, None)
            return
        prev, current, at = self.changes.get(key, (None, value, now))
        if current != value:
            self.changes[key] = (current, value, now)
            return
        self.changes[key] = (prev, current, at)
        if prev is not None and 0 < now-at <= lifetime:
            return prev, at

    def observe(self, session, groups, camera, active, race, timed, pits, pace, label):
        now = session['currentEventTime']
        key = (session['session'], session['trackName'], session.get('startEventTime'))
        if key != self.key or self.last is None or not 0 <= now-self.last <= 8:
            self.reset()
            self.key, self.start = key, now
        self.pit_headline = None
        self.timed_pits = ()
        if self.last == now:
            self.pit_candidate = None
            return ()
        self.last = now
        cars = sorted((c for g in groups.values() for c in g), key=lambda c: c['position'])
        if (not (race or timed) or len(cars) > 256 or len({c['position'] for c in cars}) != len(cars)
                or any(re.fullmatch(r'slot\s*#?\s*\d+|unknown', c['name'], re.I) for c in cars)):
            self.reset()
            return ()
        phase = session.get('gamePhase')
        flag = neutralisation(session)
        green = flag == 'green'
        if timed:
            pits = self.timed_pits = self.pits.observe(session, groups, green, active)
            self.pace.observe(session, groups, green, active)
            pace = self.pace
        notes = list(self.general(session, cars, groups, flag, phase, label, race, active))
        if green:
            self.observe_cars(cars, now)
            self.tyres.observe(cars, pits, active, now)
            if camera and not camera.get('underYellow'):
                notes.extend(self.on_camera(camera, groups[camera['cls']], cars, session,
                                            active, timed, pits, pace))
        else:
            self.tyres.reset()
            self.changes = {k:v for k,v in self.changes.items() if isinstance(k, str)}
        # Promote a confirmed stop only if this car remains on screen.
        candidate = None
        if camera and camera['rank'] <= 3 and now >= 60:
            pit = next((n for n in notes if n.kind in ('pit_entry', 'pit_exit')), None)
            if pit:
                candidate = (identity(camera), camera['cls'], pit.kind, pit.fact)
                if candidate == self.pit_candidate:
                    entry = pit.kind == 'pit_entry'
                    story = (f"{driver(camera)} entra en boxes. Ocupa el puesto {camera['rank']} "
                             f"de {camera['cls']}." if entry else pit.lines[0])
                    self.pit_headline = dict(title='ENTRADA EN BOXES' if entry else 'SALIDA DE BOXES',
                                             metric='BOXES' if entry else 'EN PISTA', story=story,
                                             detail='Primeros de categoría', _bulletin_at=pit.fact[0])
        self.pit_candidate = candidate
        return tuple(sorted(notes, key=lambda note: note.pause))

    def general(self, session, cars, groups, flag, phase, label, race, active):
        now = session['currentEventTime']
        track = session['trackName'].replace('_', ' ')
        mode = label.lower()
        change = self.change('flag', flag or None, now, 12)
        if phase == 8:
            if race and cars[0]['position'] == 1 and status(cars[0]) == 'finished':
                winner = driver(cars[0])
                text = f'Bandera a cuadros en {track}. Victoria de {winner}.'
                podium = (winner,)
                if len(cars) >= 3 and all(c['position'] == i and status(c) == 'finished'
                                          for i, c in enumerate(cars[:3], 1)):
                    podium = tuple(driver(c) for c in cars[:3])
                    text += f' Completan el podio {driver(cars[1])} y {driver(cars[2])}.'
                yield Note('finish', podium, (text,), 2, 86400, True)
                for cls, group in groups.items():
                    if group[0] is not cars[0] and status(group[0]) == 'finished':
                        yield Note('class_finish', (cls, driver(group[0])), (f'En {cls}, la victoria es para {driver(group[0])}.',),
                                   9, 15, True)
            elif not race:
                yield Note('finish', (), (f'Termina la sesión de {mode} en {track}.',), 3, 60, True)
            return
        if flag in ('yellow', 'safety', 'fcy'):
            line = {'yellow': 'Bandera amarilla en el circuito.',
                    'safety': 'Sale el coche de seguridad.',
                    'fcy': 'Bandera amarilla en todo el circuito. La sesión queda neutralizada.'}[flag]
            yield Note('flag', (flag, self.changes['flag'][2]), (line,), 3, 15, True)
            return
        if flag != 'green':
            return
        if change:
            yield Note('restart', (change[1],), ('Bandera verde. La pista vuelve a estar libre.',
                                                 'Vuelve la bandera verde en el circuito.'), 4, 25, True)
        if now-self.start <= 36 and session.get('numberOfVehicles') == len(cars) and len(cars) > 1:
            yield Note('welcome', (), (f'Estamos en {track}. Seguimos la carrera con {len(cars)} coches.'
                       if race else f'Sesión de {mode} en {track}, con {len(cars)} participantes.',), 12, 300, True)
        seconds = remaining(session)
        if seconds:
            for minutes in (60, 30, 20, 15, 10, 5, 2, 1):
                if minutes*60-18 < seconds <= minutes*60:
                    amount = 'el último minuto' if minutes == 1 else f'los últimos {minutes} minutos'
                    yield Note('clock', (minutes,), (f'Entramos en {amount} de {mode}.',
                               f'En {track} ya estamos en {amount} de {mode}.'), 12, 45, True)
        if not race and now-self.start >= 75:
            for cls, group in groups.items():
                if len(group) < 3 or not all(positive(c.get('bestLapTime')) for c in group):
                    continue
                times = [c['bestLapTime'] for c in group]
                if times != sorted(times) or len(set(times[:3])) < 3:
                    continue
                names = tuple(driver(c) for c in group[:3])
                yield Note('timed_top', (cls, names), (f'Repasamos los tiempos de {cls}. '
                           f'{names[0]} encabeza la tabla por delante de {names[1]} y {names[2]}.',
                           f'Así están los tres primeros de {cls}. {names[0]}, {names[1]} y {names[2]}.'), 32, 240, True)
        if (now-self.start >= 90 and len(cars) >= 3 and all(active(c) and not c.get('underYellow')
                for c in cars[:3]) and all(positive(c.get('bestLapTime')) for c in cars[:3])):
            if race and len(groups) > 1:
                leaders = tuple((cls, driver(g[0])) for cls,g in groups.items() if active(g[0]))
                if 2 <= len(leaders) <= 4:
                    text = ', '.join(f'{name} en {cls}' for cls,name in leaders)
                    yield Note('leaders', leaders, (f'Repasamos los líderes por categoría. {text}.',), 34, 240, True)
            if race:
                names = tuple(driver(c) for c in cars[:3])
                yield Note('top', names, (f'En la general manda {names[0]}. '
                           f'Le siguen {names[1]} y {names[2]}.',), 38, 300, True)

    def observe_cars(self, cars, now):
        present = set()
        for c in cars:
            key = identity(c)
            if c.get('disconnected') or c.get('suspended'):
                continue
            present.add(key)
            penalty = c.get('penalties')
            self.change((key, 'penalty'), penalty if valid_lap(penalty) else None, now)
            self.change((key, 'status'), status(c), now)
            self.change((key, 'tyres'), compound(c) or None, now)
            number = str(c.get('carNumber') or '')
            if number.isdigit() and isinstance(c.get('vehicleName'), str) and c['vehicleName']:
                stable = (c['slot'], c['cls'], number, str(c['vehicleName']))
                present.add(stable)
                self.change((stable, 'driver'), c['name'], now)
        self.changes = {k:v for k,v in self.changes.items() if isinstance(k, str) or k[0] in present}

    def on_camera(self, c, group, cars, session, active, timed, pits, pace):
        now, key = session['currentEventTime'], identity(c)
        name, cls, rank = driver(c), c['cls'], c['rank']
        lap, best = c.get('lapsCompleted'), c.get('bestLapTime')
        number = str(c.get('carNumber') or '').strip('#')
        vehicle = re.sub(r'#\s*\d+', '', str(c.get('vehicleName') or '')).replace('_', ' ').strip(' -')
        def changed(k):
            prev, cur, at = self.changes.get(k, (None, None, now))
            return prev if 0 < now-at <= 18 else None
        if terminal_status(c.get('finishStatus')):
            if changed((key, 'status')) is not None and status(c) in ('dnf', 'retired', 'dq', 'dsq'):
                text = 'ha quedado fuera de carrera' if status(c) in ('dnf', 'retired') else 'ha sido descalificado'
                yield Note('out', (), (f'{name} {text}.',), 6, 12)
            return
        penalty = changed((key, 'penalty'))
        if penalty is not None and c['penalties'] > penalty:
            yield Note('penalty', (c['penalties'],), (f'La clasificación registra una nueva penalización para {name}.',), 8, 24)
        if number.isdigit() and vehicle:
            previous = changed(((c['slot'], cls, number, str(c['vehicleName'])), 'driver'))
            if previous:
                previous = re.sub(r'#\d+$', '', previous)
                yield Note('swap', (previous,), (f'Cambio de piloto en el coche número {number}. '
                           f'{name} toma el relevo de {previous}.',), 8, 30)
        for event in pits:
            if event['subject'] is not c or event['kind'] not in ('entry', 'exit') or now-event['at'] > 12:
                continue
            if event['kind'] == 'entry':
                lines = (f'{name} entra en boxes.', f'Camino de boxes el coche de {name}.',
                         f'{name} deja la pista y toma la calle de boxes.')
            else:
                detail = ''
                change = self.tyres.first_change(c, event['at'])
                if change == 'wet':
                    detail = ' Es el primer cambio a neumáticos de lluvia que vemos en su categoría.'
                elif change == 'dry':
                    detail = ' Es el primer cambio a neumáticos de seco que vemos en su categoría.'
                elif changed((key, 'tyres')) and compound(c) and tyre_family(c):
                    detail = f' Ahora monta neumáticos {compound(c)}.'
                elif positive(c.get('lastPitStopTime'), 300):
                    detail = f' La última parada ha durado {round(c["lastPitStopTime"]*1000)} ms.'
                lines = (f'{name} vuelve a pista en el puesto {rank} de {cls}.{detail}',
                         f'Sale de boxes {name}. Ocupa la posición {rank} en {cls}.{detail}')
            yield Note('pit_'+event['kind'], (event['at'],), lines, 9, 24)
        if not active(c) or not valid_lap(lap):
            return
        comparison = self.tyres.pair(c, group, pace, now)
        if comparison:
            other, family, gain = comparison
            mine, theirs = ('lluvia', 'seco') if family == 'wet' else ('seco', 'lluvia')
            rival = driver(other)
            delta = round(abs(gain)*1000)
            verb = 'más rápido' if gain > 0 else 'más lento'
            yield Note('tyre_pace', (identity(other), family, gain > 0),
                       (f'Con gomas de {mine}, {name} ha rodado de media {delta} ms {verb} '
                        f'que {rival} con las de {theirs} en las dos últimas vueltas.',
                        f'{name} lleva neumáticos de {mine} y {rival} de {theirs}. '
                        f'En los dos últimos giros, {name} ha sido {delta} ms {verb} por vuelta.'), 24, 180)
        if number.isdigit() and len(number) <= 3:
            label = (vehicle or 'coche') + ' número ' + number
            yield Note('profile', (), (f'Seguimos a {name} con el {label}. Ocupa el puesto {rank} de {cls}.',
                       f'En pantalla, el {label} de {name}, en la posición {rank} de {cls}.',
                       f'Vamos con {name}, al volante del {label}. Marcha en el puesto {rank} de su categoría.'), 29, 100)
        if positive(best) and lap > 0 and lap % 5 == 0:
            yield Note('distance', (lap,), (f'{name} suma ya {int(lap)} vueltas en esta sesión. '
                       f'Su mejor registro es {fmt_lap(best)}.',
                       f'Van {int(lap)} vueltas para {name}, que ocupa el puesto {rank} de {cls}.'), 31, 155)
        if positive(best):
            yield from lap_notes(c, group, pace, timed)
        fuel = resource_fraction(c, 'fuel')
        energy = resource_fraction(c, 've')
        if fuel is not None and .01 <= fuel <= .85:
            yield Note('fuel', (int(fuel*4),), (f'A {name} le queda un {round(fuel*100)} por ciento de combustible.',
                       f'El depósito de {name} está al {round(fuel*100)} por ciento.'), 33, 150)
        if energy is not None and .20 < energy <= .8:
            yield Note('energy', (int(energy*4),), (f'{name} cuenta con un {round(energy*100)} por ciento de energía virtual.',), 36, 180)
        if not timed:
            yield from strategy_notes(c, group, cars, session)


def lap_notes(c, group, pace, timed):
    name, cls, rank = driver(c), c['cls'], c['rank']
    best, last, lap = c['bestLapTime'], c.get('lastLapTime'), c['lapsCompleted']
    leader = best_of(group)
    record = fmt_lap(best)
    if timed:
        estimate, elapsed = c.get('estimatedLapTime'), c.get('timeIntoLap')
        sector, personal = c.get('currentSectorTime1'), c.get('bestSectorTime1')
        if (positive(estimate) and positive(elapsed) and positive(sector) and sector <= elapsed
                and .85*best <= estimate < best-.05 and 3 <= estimate-elapsed <= 16):
            yield Note('attempt', (lap,), (f'Atención a {name}. El tiempo estimado apunta a una mejora personal.',
                       f'{name} llega al final de la vuelta con opciones de mejorar su registro.'), 9, 40)
        second, previous = c.get('currentSectorTime2'), c.get('lastSectorTime2')
        # Compare like-for-like split readings. Do not treat a cumulative
        # sector-two split as the duration of the second sector alone.
        if (lap >= 1 and positive(sector) and positive(elapsed) and positive(second)
                and positive(previous) and max(second, sector) <= elapsed < best*1.10
                and .90*previous <= second < previous-.10 and previous < best):
            gain = round((previous-second)*1000)
            yield Note('sector', (lap,), (f'Al paso por el segundo sector, {name} mejora '
                       f'en {gain} ms la referencia de la vuelta anterior.',
                       f'{name} rebaja en {gain} ms su registro anterior en el segundo parcial.'), 13, 45)
        elif not positive(second) and positive(sector) and positive(personal) and .8*personal < sector < personal-.05:
            gain = round((personal-sector)*1000)
            field = [car.get('bestSectorTime1') for car in group]
            target = ('el mejor parcial de su categoría' if all(positive(t) for t in field)
                      and sector < min(field)-.001 else 'su mejor parcial')
            yield Note('sector', (lap,), (f'{name} rebaja {target} en el primer sector. '
                       f'Gana {gain} ms respecto a su referencia personal.',), 13, 45)
        if leader is c and len(group) > 1 and rank == 1:
            yield Note('benchmark', (best,), (f'El tiempo a batir en {cls} sigue siendo el de {name}, {record}.',
                       f'{name} encabeza la tabla de {cls} con una vuelta de {record}.'), 28, 100)
        elif leader and leader['rank'] == 1 and best > leader['bestLapTime']:
            gap = round((best-leader['bestLapTime'])*1000)
            if gap > 0:
                yield Note('benchmark', (best, leader['slot'], leader['bestLapTime']),
                           (f'{name} está a {gap} ms de {driver(leader)}, que marca la referencia en {cls}.',
                            f'La mejor vuelta de {name} es {record}. Le separan {gap} ms del primer puesto de {cls}.'), 26, 90)
        if rank > 1:
            ahead = group[rank-2]
            target = ahead.get('bestLapTime')
            if positive(target) and .001 <= best-target <= .8 and ahead is not leader:
                gap = round((best-target)*1000)
                yield Note('next_time', (ahead['slot'], target, best),
                           (f'Solo {gap} ms separan a {name} del tiempo de {driver(ahead)}, en el puesto {rank-1}.',), 25, 80)
    elif leader is c and len(group) > 1 and lap > 0:
        yield Note('fastest', (best,), (f'La vuelta rápida de carrera en {cls} es de {name}, con {record}.',
                   f'{name} tiene el mejor giro de {cls} hasta ahora. Su tiempo es {record}.'), 24, 80)
    if positive(last) and best <= last < best*1.08 and lap >= 2:
        delta = round((last-best)*1000)
        if delta >= 10:
            yield Note('last_lap', (int(lap)//3,), (f'{name} ha completado la última vuelta en {fmt_lap(last)}. '
                       f'Se ha quedado a {delta} ms de su mejor tiempo.',
                       f'En el último paso por meta, {name} ha marcado {fmt_lap(last)} en {cls}.'), 32, 90)
    samples = pace.tracks.get(PaceNews.track_key(c), {}).get('samples', ())
    if len(samples) == 3 and samples[-1][0] == lap:
        values = [t for _, t in samples]
        spread = round((max(values)-min(values))*1000)
        if 0 < spread <= 500:
            yield Note('steady', (int(lap)//5,), (f'Ritmo muy regular de {name}. Apenas {spread} ms '
                       'entre la más rápida y la más lenta de sus tres últimas vueltas.',
                       f'{name} encadena tres giros en un margen de solo {spread} ms.',
                       f'La constancia de {name} se refleja en el crono. Sus tres últimas vueltas caben en {spread} ms.'), 24, 120)
        elif values[0] > values[1] > values[2] and spread >= 300:
            yield Note('trend', (int(lap)//5,), (f'{name} ha bajado su tiempo dos vueltas seguidas. '
                       f'En total ha recortado {spread} ms.',), 25, 120)
        if spread <= 2500 and min(values) >= best-.005:
            average = fmt_lap(sum(values)/3)
            yield Note('average', (int(lap)//4,), (f'{name} ha completado las tres últimas vueltas '
                       f'con una media de {average}.', f'El ritmo medio de {name} en sus tres últimos giros es de {average}.'), 34, 160)


def strategy_notes(c, group, cars, session):
    name, rank, cls = driver(c), c['rank'], c['cls']
    stops = c.get('totalPitStops')
    ahead = group[rank-2] if rank > 1 else None
    if valid_lap(stops) and stops > 0:
        count = 'una parada' if stops == 1 else f'{int(stops)} paradas'
        text = f'{name} lleva {count} y ocupa el puesto {rank} de {cls}.'
        if ahead and positive(ahead.get('totalPitStops'), 100) and ahead['totalPitStops'] != stops:
            other = ahead['totalPitStops']
            text = (f'{name} lleva {count}. Por delante, {driver(ahead)} ha hecho '
                    + ('una.' if other == 1 else f'{int(other)}.'))
        yield Note('stops', (stops,), (text,), 32, 150)
    if compound(c):
        yield Note('compound', (compound(c),), (f'{name} está haciendo este relevo con neumáticos {compound(c)}.',), 38, 240)
    front, rear = c.get('frontWear'), c.get('rearWear')
    if positive(front, 1.001) and positive(rear, 1.001) and abs(front-rear) >= .08:
        diff = round(abs(front-rear)*100)
        yield Note('wear', (int(diff/10),), (f'En el coche de {name} hay una diferencia de {diff} '
                   'puntos porcentuales de desgaste entre los dos ejes.',), 40, 240)
    if (ahead and valid_lap(c.get('lapsBehindLeader')) and valid_lap(ahead.get('lapsBehindLeader'))
            and not ahead.get('pitting') and not terminal_status(ahead.get('finishStatus'))
            and c['lapsBehindLeader']-ahead['lapsBehindLeader'] >= 1
            and valid_lap(ahead.get('lapsCompleted')) and ahead['lapsCompleted'] > c['lapsCompleted']):
        deficit = int(c['lapsBehindLeader']-ahead['lapsBehindLeader'])
        laps = 'una vuelta' if deficit == 1 else f'{deficit} vueltas'
        yield Note('laps_down', (ahead['slot'], deficit), (f'En la clasificación de {cls}, {name} está a '
                   f'{laps} de {driver(ahead)}, que ocupa el puesto {rank-1}.',), 34, 180)
    if ahead and not (ahead.get('pitting') or ahead.get('underYellow') or terminal_status(ahead.get('finishStatus'))):
        gap = class_gap(ahead, c)
        if gap and 6 < gap < 45 and positive(c.get('bestLapTime')):
            yield Note('reference', (ahead['slot'], int(gap/10)), (f'En {cls}, la referencia de {name} es '
                       f'{driver(ahead)}. Les separan {round(gap*1000)} ms.',), 35, 155)
    length = session.get('trackLength')
    distance = c.get('lapDistance')
    if positive(length, 50000) and length > 500 and positive(distance, length):
        nearby = []
        for other in cars:
            other_d = other.get('lapDistance')
            if (other['cls'] != cls and positive(other_d, length) and not other.get('pitting')
                    and not other.get('inGarageStall') and not other.get('disconnected')
                    and not other.get('suspended') and not other.get('underYellow')
                    and not terminal_status(other.get('finishStatus'))
                    and 0 < (other_d-distance) % length < 65):
                nearby.append(((other_d-distance) % length, other))
        if nearby:
            other = min(nearby, key=lambda x:x[0])[1]
            yield Note('traffic', (other['slot'], c['lapsCompleted']),
                       (f'Tráfico de otra categoría para {name}. Justo por delante rueda {driver(other)}, de {other["cls"]}.',), 18, 75)
