"""NarradorLMU: local, read-only browser-source prototype. Python standard library."""
import argparse
import hashlib
from functools import lru_cache
import json
import math
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from collections import deque
from .position_news import PositionNews
from .timed_news import TimedNews, fmt_lap
from .energy_news import EnergyNews
from .resources import resource_text
from .secondary_news import SecondaryNews, class_gap
from .sporting_memory import SportingMemory
from .pace_news import PaceNews
from .camera_notes import camera_notes
from .session_commentary import Note, SessionCommentary, neutralisation
from .weather_news import WeatherNews
from .strategy_weather import WeatherStrategy
from .pit_news import PitNews
from .driver_status import terminal_status
from .bridge import BridgeUnavailable, read_bridge, decode_snapshot
from .replay_memory import ReplayMemory
from .incident_news import IncidentNews, IncidentConsequences, collision_cars, collision_text
from .idioma import localize
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler

ROOT = Path(__file__).resolve().parent
DEFAULTS = dict(height=25, width=97, transparency=20, bottom=2, position='bottom', font=100, secondary=True)
SETTINGS = ROOT / 'settings.json'
LOCK = threading.Lock()
# Risan Apps - modo piloto: el narrador ni se ve ni habla.
PAUSED = False


def number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def positive_int(v):
    return number(v) and v > 0 and int(v) == v


def clean(v):
    return ' '.join(v.split())[:100] if isinstance(v, str) else ''


def settings(raw):
    raw = raw if isinstance(raw, dict) else {}
    out = DEFAULTS.copy()
    for key, lo, hi in [('height', 12, 35), ('width', 65, 100), ('transparency', 0, 100), ('bottom', 0, 15), ('font', 80, 125)]:
        value = raw.get(key)
        if number(value):
            out[key] = max(lo, min(hi, int(value)))
    if raw.get('position') in ('top', 'bottom'):
        out['position'] = raw['position']
    if type(raw.get('secondary')) is bool:
        out['secondary'] = raw['secondary']
    return out


def read_settings():
    try:
        return settings(json.loads(SETTINGS.read_text(encoding='utf-8')))
    except (OSError, ValueError):
        return DEFAULTS.copy()


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


OPENER = build_opener(ProxyHandler({}), NoRedirect())


def fetch(path):
    with OPENER.open('http://127.0.0.1:6397/rest/watch/' + path, timeout=3) as response:
        body = response.read(2_000_001)
        if len(body) > 2_000_000:
            raise ValueError('Respuesta excesiva')
        return json.loads(body)


def reading_seconds(story):
    """Minimum editorial reading window for a still valid story."""
    length = len(story) if isinstance(story, str) else 0
    return 8 if length <= 60 else 12 if length <= 120 else 16 if length <= 180 else 20


def fmt_gap(gap):
    return f'{gap:.2f}'.replace('.', ',') + ' s'


def fmt_time(v):
    if not number(v) or v < 0:
        return '—'
    n = int(v)
    return f'{n//3600:02d}:{n//60%60:02d}:{n%60:02d}'


def practice_benchmark(subject, group):
    """Compare verified best laps, not live distances or inferred overtakes."""
    if len(group) < 2 or len({c['position'] for c in group}) != len(group):
        return None
    if any(not number(c.get('bestLapTime')) or c['bestLapTime'] <= 0 for c in group):
        return None
    ordered = sorted(group, key=lambda c: c['bestLapTime'])
    if any(a['bestLapTime'] == b['bestLapTime'] for a, b in zip(ordered, ordered[1:])):
        return None
    best = ordered[0]
    if best['slot'] == subject['slot']:
        rival = ordered[1]
        delta = rival['bestLapTime'] - best['bestLapTime']
        relation = 'advantage'
    else:
        rival = best
        delta = subject['bestLapTime'] - best['bestLapTime']
        relation = 'deficit'
    if delta < .01:
        return None
    return relation, rival['name'], fmt_gap(delta)


def timed_voice_variant(kind, name, category, metric, gain_ms=None):
    """Stable lexical variety for the same confirmed event, without changing facts."""
    variants = {
        'personal': (
            f'{name} mejora en {category}: {metric}. Gana {gain_ms} ms.',
            f'Nueva mejor vuelta de {name} en {category}: {metric}. Recorta {gain_ms} ms.',
            f'{name} baja su marca en {category} a {metric}. Mejora {gain_ms} ms.',
            f'Paso por meta de {name} en {category}. Marca {metric}. Gana {gain_ms} ms.',
            f'{name} firma su mejor giro en {category} con {metric}. Ha recortado {gain_ms} ms.',
            f'Nuevo registro personal para {name} en {category}. {metric}. Una mejora de {gain_ms} ms.',
        ),
        'first': (
            f'{name} registra su primer tiempo en {category}: {metric}.',
            f'Primer tiempo de {name} en {category}: {metric}.',
            f'{name} se estrena en la tabla de {category} con {metric}.',
            f'Ya tenemos la primera referencia de {name} en {category}. Ha marcado {metric}.',
            f'{name} completa su primera vuelta cronometrada en {category} con {metric}.',
        ),
        'class_best': (
            f'{name} marca el mejor tiempo de {category}: {metric}.',
            f'Nueva referencia en {category}: {name} con {metric}.',
            f'{name} logra la mejor vuelta de {category}: {metric}.',
            f'Cambia la referencia de {category}. {name} acaba de marcar {metric}.',
            f'El crono se para en {metric} para {name}. Es el mejor tiempo de {category}.',
            f'{name} deja el tiempo a batir en {category} en {metric}.',
        ),
    }[kind]
    key = json.dumps([kind, name, category, metric, gain_ms], ensure_ascii=False)
    return variants[int(hashlib.sha256(key.encode('utf-8')).hexdigest()[:8], 16) % len(variants)]


def build_story(session, standings, director=None):
    if not isinstance(session, dict) or not isinstance(standings, list):
        raise ValueError('Datos no válidos')
    mode = clean(session.get('session'))
    track = clean(session.get('trackName'))
    if not mode or not track or not number(session.get('currentEventTime')):
        raise ValueError('Sesión incompleta')
    cars = []
    for r in standings:
        if not isinstance(r, dict):
            continue
        name, cls = clean(r.get('driverName')), clean(r.get('carClass'))
        slot = r.get('slotId', r.get('slotID'))
        if name and cls and positive_int(r.get('position')) and type(slot) is int and slot >= 0:
            cars.append(dict(r, name=name, cls=cls, slot=slot))
    if not cars or len({c['slot'] for c in cars}) != len(cars):
        raise ValueError('Clasificación ausente o incoherente')
    groups = {}
    for c in sorted(cars, key=lambda x:x['position']):
        group = groups.setdefault(c['cls'], [])
        group.append(c)
        c['rank'] = len(group)
    race = mode.upper().startswith('RACE')
    timed = mode.upper().startswith(('PRACTICE', 'QUAL', 'WARMUP', 'TESTDAY', 'HYPERPOLE'))
    context = 'CARRERA' if race else 'CLASIFICACIÓN' if mode.upper().startswith(('QUAL', 'HYPERPOLE')) else 'ENTRENAMIENTOS' if timed else mode
    active = lambda c: not (c.get('pitting') or c.get('inGarageStall') or c.get('disconnected') or c.get('suspended')) and not terminal_status(c.get('finishStatus'))
    focused = [c for c in cars if c.get('focus') is True or c.get('hasFocus') is True]
    focus = focused[0] if len(focused) == 1 else None
    # Only the live bridge has a validated session and camera snapshot.
    on_air = bool(director and director.live_identity is not None)
    if focus and (focus.get('disconnected') or focus.get('suspended')):
        focus = None
    camera = focus if on_air else None
    pairs = []
    green = (race and session.get('gamePhase') == 5
             and str(session.get('yellowFlagState', '')).strip().casefold() in ('', 'none', '0'))
    if green:
        for group in groups.values():
            for a,b in zip(group,group[1:]):
                if not active(a) or not active(b) or a.get('underYellow') or b.get('underYellow'):
                    continue
                gap = class_gap(a, b)
                if number(gap) and 0<gap<=3.0:
                    pairs.append((gap,a,b))
    if director:
        previous_trends = dict(director.history)
    selected = director.choose(session, pairs, green, focus=focus) if director else next(((g,a,b,False) for g,a,b in sorted(pairs,key=lambda p:p[0]) if g<=1.2),None)
    position_event = director.positions.observe(session, groups, green, active) if director else None
    if director:
        director.update_position_context(previous_trends, position_event, session, green)
        director.observe_rivalry(session, groups, green, active, position_event)
    followup = director.observe_followup(session, groups, green, active, position_event) if director else None
    timed_event = director.timed.observe(session, groups, timed and session.get('gamePhase') == 5
        and str(session.get('yellowFlagState', '')).strip().casefold() in ('', 'none', '0')) if director else None
    energy_event = director.energy.observe(session, groups, green, active,
        higher_priority=bool(position_event or timed_event)) if director else None
    # Track the entire field even when only one battle is being shown.
    # Preserve major headlines, including changes of class leader.
    if camera:
        if position_event and position_event[0]['rank'] != 1 and camera not in position_event:
            position_event = None
        if followup and camera not in followup[:2]:
            followup = None
        if energy_event and energy_event['subject'] != camera:
            energy_event = None
        if timed_event and timed_event['kind'] != 'class_best' and timed_event['subject']['slot'] != camera['slot']:
            timed_event = None
    excluded = set()
    chaser = None
    change_at = None
    voice_story = None
    duel = None
    if timed_event:
        subject = timed_event['subject']
        kind = timed_event['kind']
        metric = fmt_lap(timed_event['best'])
        detail = 'Vuelta completada'
        name, cls = subject['name'], subject['cls']
        old = timed_event['old_best']
        if kind == 'class_best':
            title = 'MEJOR VUELTA DE CATEGORÍA'
            story = f'{name} marca el mejor tiempo de {cls}: {metric}.'
            voice_story = timed_voice_variant(kind, name, cls, metric)
        elif kind == 'grid_gain':
            title = 'MEJORA EN CLASIFICACIÓN'
            story = f'{name} pasa de P{timed_event["old_rank"]} a P{subject["rank"]} de {cls} con {metric}.'
        elif kind == 'personal':
            title = 'MEJOR VUELTA PERSONAL'
            gain = fmt_gap(old-timed_event['best']) if old-timed_event['best'] >= .01 else f'{(old-timed_event["best"])*1000:.0f} ms'
            story = f'{name} marca {metric} en {cls}. Mejora en {gain}.'
            # The spoken improvement uses original timing precision, not the
            # two-decimal visual gap. Keep the two facts explicitly distinct.
            exact_gain = round((old-timed_event['best'])*1000)
            voice_story = timed_voice_variant(kind, name, cls, metric, exact_gain)
        else:
            title = 'PRIMER TIEMPO REGISTRADO'
            story = f'{name} registra su primer tiempo en {cls}: {metric}.'
            voice_story = timed_voice_variant(kind, name, cls, metric)
        margin = timed_event.get('lead_margin')
        if kind == 'class_best' and margin is not None:
            margin_text = fmt_gap(margin) if margin >= .01 else f'{margin*1000:.0f} ms'
            story += f' Supera el segundo mejor tiempo de la categoría por {margin_text}.'
            voice_story += f' Ventaja de {margin_text} sobre el segundo.'
        progression = timed_event.get('progression')
        if (progression and progression[3] >= 2 and progression[2] == timed_event['best']
                and progression[1] == subject.get('lapsCompleted')):
            total_gain = progression[0] - progression[2]
            gain_text = fmt_gap(total_gain) if total_gain >= .01 else f'{total_gain*1000:.0f} ms'
            story += f' Encadena {progression[3]} vueltas de mejora personal, con una ganancia total de {gain_text}.'
        gap = timed_event.get('gap_to_best')
        if gap is not None and kind in ('personal', 'grid_gain', 'first'):
            benchmark_gap = fmt_gap(gap) if gap >= .01 else f'{gap*1000:.0f} ms'
            story += f' Está a {benchmark_gap} del mejor tiempo de su categoría.'
        if director:
            director.timed.extend_reading_window(reading_seconds(story))
    elif position_event:
        subject, rival = position_event
        change_at = director.positions.since
        excluded.add(rival['slot'])
        rank = subject["rank"]
        title = "CAMBIO DE LIDERATO" if rank == 1 else "CAMBIO DE POSICIÓN"
        story = (f'{subject["name"]} pasa a liderar {subject["cls"]}, por delante de {rival["name"]} (P2).'
                 if rank == 1 else f'{subject["name"]} ocupa ahora la P{rank} de {subject["cls"]}, por delante de {rival["name"]} (P{rank+1}).')
        if director and director.position_context:
            story += ' En los segundos anteriores ya había recortado distancia con este rival.'
        if director and director.rivalry_count >= 2:
            story += f' Es el intercambio de posiciones número {director.rivalry_count} entre ambos desde el seguimiento.'
        if director:
            director.positions.extend_reading_window(reading_seconds(story))
        metric, detail = f"P{rank}", "Nueva posición de categoría"
    elif energy_event:
        subject = energy_event['subject']
        metric = f'{subject["veFraction"]*100:.0f}%'
        detail = 'Energía virtual restante'
        title = 'ESTRATEGIA ENERGÉTICA'
        remaining = f'{energy_event["remaining"]:.1f}'.replace('.', ',')
        story = (f'{subject["name"]} (P{subject["rank"]} de {subject["cls"]}) dispone de {metric} de VE; '
                 f'autonomía estimada: {remaining} vueltas al consumo reciente.')
    elif followup:
        subject, rival, gap = followup
        excluded.add(rival['slot'])
        title = 'EVOLUCIÓN DE LA LUCHA'
        metric, detail = fmt_gap(gap), f'Ventaja sobre {rival["name"]}'
        story = (f'{subject["name"]} mantiene la P{subject["rank"]} de {subject["cls"]} '
                 f'tras el cambio de posición y amplía su ventaja sobre {rival["name"]} hasta {metric}.')
        director.mark_followup_shown(session['currentEventTime'])
    elif selected:
        gap,a,b,closing=selected
        if director:
            director.class_last_shown[a["cls"]] = session["currentEventTime"]
        excluded.add(a['slot'])
        title='LUCHA POR EL LIDERATO' if a['rank']==1 else f'LUCHA POR LA POSICIÓN {a["rank"]}'
        if closing:
            title='RECORTA DISTANCIAS'
            story=f'{b["name"]} (P{b["rank"]}) recorta distancias con {a["name"]} (P{a["rank"]}); ahora está a {fmt_gap(gap)}.'
        else:
            story=f'{b["name"]} (P{b["rank"]}) rueda a {fmt_gap(gap)} de {a["name"]} (P{a["rank"]}).'
        subject=b
        metric=fmt_gap(gap)
        detail=f'Diferencia con {a["name"]}'
        if camera is a:
            # Keep the header, car, fuel and rank on the car actually on screen.
            subject, chaser = a, b['name']
            excluded.add(b['slot'])
            detail = f'Ventaja sobre {b["name"]}'
        if director:
            director.set_battle_reading_window(story)
            duel = director.confirmed_duel(title, a, b, closing)
    else:
        subject=focus or min(cars,key=lambda c:c['position'])
        if timed and director and not camera:
            subject=director.practice_subject(session, cars, subject, active)
        title='SITUACIÓN DE CARRERA' if race else 'TIEMPOS DE SESIÓN' if timed else 'INFORMACIÓN DE SESIÓN'
        best=subject.get('bestLapTime')
        if timed and number(best) and best>0:
            metric=fmt_lap(best)
            detail='Mejor vuelta'
            story=f'{subject["name"]} ocupa la P{subject["rank"]} de {subject["cls"]}. Su mejor vuelta es {metric}.'
            if director:
                benchmark = practice_benchmark(subject, groups[subject['cls']])
                if benchmark:
                    relation, rival, gap = benchmark
                    if relation == 'advantage':
                        story = f'Supera el mejor tiempo de {rival} por {gap}.'
                    else:
                        story = f'Está a {gap} del mejor tiempo de {rival}.'
        else:
            metric=f'P{subject["rank"]}'
            detail='Posición de categoría'
            story=f'{subject["name"]} ocupa la P{subject["rank"]} de {subject["cls"]}, P{subject["position"]} de la general.'
    excluded.add(subject['slot'])
    memory = director.memory.observe(session, groups, green) if director else {}
    pace = director.pace.observe(session, groups, green, active) if director else []
    pits = director.pits.observe(session, groups, green, active) if director else []
    resumed_advice = director.resume_facts(session) if director else None
    summaries = director.memory.summaries(groups, active) if director and green else ()
    extras = director.commentary.observe(session, groups, camera, active, race, timed, pits,
                                         director.pace, context) if on_air else ()
    panel_pits = pits
    if on_air and timed and session['currentEventTime'] >= 60:
        panel_pits = [item for item in director.commentary.timed_pits
                      if item['kind'] in ('entry', 'exit') and item['subject']['rank'] <= 3]
    secondary=(director.secondary.choose(session, groups, subject, excluded, active, race, timed, memory, pace, panel_pits, summaries, primary_title=title)
               if director else None)
    notes = ()
    if (camera and green and (title == 'SITUACIÓN DE CARRERA' or duel)
            and len({c['position'] for c in cars}) == len(cars)):
        notes = tuple(camera_notes(camera, groups[camera['cls']], active, memory, pace, pits, summaries))
    can_resume = bool(camera and active(camera) and not camera.get('underYellow')
                      and session.get('gamePhase') == 5 and (green or timed)
                      and str(session.get('yellowFlagState', '')).strip().lower() in ('', 'none', '0'))
    data = dict(_commentary=extras, _can_resume=can_resume, _duel=duel, _chaser=chaser, _notes=notes, _change_at=change_at,
                _shot=(camera['slot'], camera['name'], camera['cls']) if camera and (green or timed) else None,
                _sample=session['currentEventTime'], focus_slot=focus['slot'] if focus else None,
                _participants=tuple(excluded), _original_title=title, _subject_slot=subject['slot'],
                voice_story=voice_story,secondary=secondary,track=track,session=context,clock=fmt_time(session['currentEventTime']),title=title,story=story,name=subject['name'],category=subject['cls'],rank=f'P{subject["rank"]}',vehicle=clean(subject.get('vehicleName')),metric=metric,detail=detail,ve=resource_text(subject, 've'),fuel=resource_text(subject, 'fuel'),focus=focus['name'] if focus else '',status='live')
    if on_air and (race or timed):
        running = neutralisation(session) == 'green'
        report = director.weather.observe(session, running)
        analysis = director.strategy.observe(session, cars, camera, active, running, report,
                                             director.energy if camera is subject and green else None, resumed_advice)
        data['_commentary'] = analysis + data['_commentary']
        if report:
            data['weather'] = report
        if running:
            data['_commentary'] += tuple(
                Note(kind, key, (line,), pause, 480 if kind == 'weather' else 180, True)
                for kind, key, line, pause in director.weather.reports(report))
            routine = title in ('SITUACIÓN DE CARRERA', 'TIEMPOS DE SESIÓN')
            # A sustained battle can otherwise hide every confirmed rain transition.
            if routine or title.startswith('LUCHA POR '):
                headline = director.weather.headline(report, track.replace('_', ' '))
                if not headline and routine and camera is subject:
                    headline = director.commentary.pit_headline
                if headline:
                    data.update(headline)
    return data



def build_incident_story(base, incident, car):
    name = clean(incident['driverName'])
    estimated = incident['severityEstimated']
    severity = {'LIGHT':'Leve','MODERATE':'Moderado','SEVERE':'Grave','CRITICAL':'Muy grave'}[incident['severity']]
    story = (f'Se ha registrado un contacto de {name} con nuevos daños físicos.' if estimated
             else f'Se ha registrado un accidente de {name}. Clasificación del detector: {severity.lower()}.')
    cars = collision_cars(incident.get('participants'), name, incident.get('slotId'))
    if cars:
        story = f'Incidente entre {collision_text(cars)}.'
    return dict(base, _incident_cars=cars, _subject_slot=incident.get('slotId'),
                title='INCIDENTE REGISTRADO', story=story, name=name,
                category=clean(car.get('carClass')), vehicle=clean(car.get('vehicleName')),
                rank='—', ve='—', fuel='—', metric='Daños' if estimated else severity,
                detail='Gravedad estimada' if estimated else 'Clasificación del detector',
                secondary=None, incident_id=incident['eventId'], incident_event_time=incident.get('eventTime'))


def build_replay_story(replay, demo=False):
    """Never combine a historical incident with live standings or live VE."""
    kind = replay.get('kind')
    name = clean(replay.get('driver_name')) if kind == 'incident' else ''
    event_time = replay.get('event_time') if kind == 'incident' else None
    severity = {'LIGHT':'Leve','MODERATE':'Moderado','SEVERE':'Grave','CRITICAL':'Muy grave'}.get(str(replay.get('severity')), '') if kind == 'incident' else ''
    estimated = replay.get('severity_estimated') is True
    title = 'INCIDENTE REGISTRADO' if kind == 'incident' else 'IMÁGENES EN REPETICIÓN'
    story = (f'Repetición del incidente registrado de {name}.' if name else
             'Repetición de un incidente registrado.' if kind == 'incident' else
             'La retransmisión muestra imágenes anteriores de la sesión.')
    cars = collision_cars(replay.get('participants'), name) if name else []
    drivers = name
    if cars:
        story = f'Repetición del incidente entre {collision_text(cars)}.'
        drivers = ' / '.join((('#' + c['carNumber'] + ' ') if c['carNumber'] else '')
                              + c['driverName'] for c in cars)
    return dict(status='demo_replay' if demo else 'replay', session='REPETICIÓN', _incident_cars=cars,
                name=name or 'Repetición', title=title, story=story,
                replay_kind=kind, replay_driver=drivers, incident_event_time=event_time,
                replay_context=('Contacto con daños · gravedad estimada' if estimated and kind == 'incident' else
                                'Accidente · ' + severity if severity else
                                'Incidente registrado' if kind == 'incident' else ''),
                metric=fmt_time(event_time) if number(event_time) and event_time > 0 else '',
                detail='Tiempo del incidente en sesión' if number(event_time) and event_time > 0 else '')


class StoryDirector:
    """Observational gap trends and bounded rotation. No simulator commands."""
    def __init__(self):
        self.positions = PositionNews()
        self.timed = TimedNews()
        self.energy = EnergyNews()
        self.secondary = SecondaryNews()
        self.memory = SportingMemory()
        self.pace = PaceNews()
        self.pits = PitNews()
        self.commentary = SessionCommentary()
        self.weather = WeatherNews()
        self.strategy = WeatherStrategy()
        self.reset()

    def reset(self):
        self.live_identity = self.checkpoint = None
        self.resumed = False
        self.timed.reset()
        self.energy.reset()
        self.secondary.reset()
        self.memory.reset()
        self.pace.reset()
        self.pits.reset()
        self.commentary.reset()
        self.weather.reset()
        self.strategy.reset()
        self.editorial_key = self.editorial_clock = self.editorial_current = None
        self.editorial_since = None
        self.editorial_seen = {}
        self.positions.reset()
        self.reset_trends()

    def pause_live(self, instance, *, replay=False):
        now = time.monotonic()
        saved = self.checkpoint
        if self.live_identity is not None and (self.memory.clock is not None or self.strategy.episodes):
            saved = ReplayMemory(self.live_identity, self.memory, self.pits, now, self.strategy)
        self.reset()
        if saved is not None and saved.valid(instance, now):
            if replay:
                saved.confirmed = True
                saved.last_replay = now
            self.checkpoint = saved

    def begin_live(self, identity):
        if self.live_identity is not None and self.live_identity != identity:
            self.reset()
        self.live_identity = identity

    def resume_facts(self, session=None):
        saved, self.checkpoint = self.checkpoint, None
        self.resumed = (saved is not None and
                        saved.restore(self.live_identity, self.memory, self.pits, time.monotonic()))
        if saved and session and self.live_identity:
            return saved.advice_for(self.live_identity, session, time.monotonic())

    def practice_subject(self, session, cars, preferred, active):
        """Rotate fresh, verified session facts instead of following every camera cut."""
        now = session['currentEventTime']
        key = (session['session'], session['trackName'], session.get('startEventTime'))
        if (key != self.editorial_key or self.editorial_clock is None
                or now < self.editorial_clock or now-self.editorial_clock > 10):
            self.editorial_seen = {}
            self.editorial_current = self.editorial_since = None
        self.editorial_key, self.editorial_clock = key, now
        def signature(c):
            best = c.get('bestLapTime')
            return (c['slot'], c['name'], c['cls'], c['rank'],
                    fmt_lap(best) if number(best) and best > 0 else None)
        candidates = [c for c in cars if active(c)]
        if self.editorial_current is None and any(c['slot'] == preferred['slot'] for c in candidates):
            sig = signature(preferred)
            self.editorial_current, self.editorial_since = sig, now
            self.editorial_seen[sig] = now
            return preferred
        if not candidates:
            self.editorial_current = self.editorial_since = None
            return preferred
        self.editorial_seen = {k:t for k,t in self.editorial_seen.items() if now-t <= 180}
        current = next((c for c in candidates if signature(c) == self.editorial_current), None)
        if current is not None and now-self.editorial_since < 12:
            return current
        # Once the field has been covered, rotate the least recently seen
        # active cars instead of holding a single card for the full 180 s.
        alternatives = [c for c in candidates if c is not current]
        fresh = [c for c in alternatives if signature(c) not in self.editorial_seen]
        if fresh:
            chosen = min(fresh, key=lambda c: (signature(c)[-1] is None, c['slot'] != preferred['slot'], c['rank'], c['slot']))
        elif current is not None and (not alternatives or now-self.editorial_since < 24):
            return current
        else:
            chosen = min(alternatives, key=lambda c: (self.editorial_seen.get(signature(c), -1e9), c['rank'], c['slot']))
        sig = signature(chosen)
        self.editorial_current, self.editorial_since = sig, now
        self.editorial_seen[sig] = now
        if len(self.editorial_seen) > 512:
            del self.editorial_seen[min(self.editorial_seen, key=self.editorial_seen.get)]
        return chosen

    def reset_trends(self):
        self.session = None
        self.clock = None
        self.history = {}
        self.last_shown = {}
        self.class_last_shown = {}
        self.position_context = None
        self.followup = None
        self.rivalries = {}
        self.rivalry_count = 0
        self.rivalry_event = None
        self.battle_reading_window = 12
        self.current = None
        self.since = None

    def update_position_context(self, previous_trends, event, session, green):
        """Link a confirmed classification change to an immediately preceding gap trend."""
        now = session['currentEventTime']
        if not green:
            self.position_context = None
            return
        if event:
            winner, loser = event
            key = self.pair_key(loser, winner)
            if self.position_context and self.position_context[0] == key:
                return
            self.position_context = None
            return
        old_context = self.position_context
        self.position_context = None
        # A pending adjacent swap is only evidence after PositionNews confirms it.
        for cls, winner, loser, rank, roster in self.positions.pending.values():
            key = (cls, loser[0], loser[1], winner[0], winner[1])
            if old_context and old_context[0] == key and now == old_context[1]:
                self.position_context = old_context
                break
            hist = previous_trends.get(key)
            if not hist or len(hist) < 3:
                continue
            if (0 < now-hist[-1][0] <= 10
                    and hist[-1][0]-hist[0][0] >= 6
                    and hist[0][1]-hist[-1][1] >= .25
                    and all(y[1]<=x[1]+.05 for x,y in zip(hist,list(hist)[1:]))):
                self.position_context = (key, now)
                break

    def observe_rivalry(self, session, groups, green, active, event):
        """Remember confirmed adjacent classification exchanges, not physical passes."""
        now = session['currentEventTime']
        self.rivalry_count = 0
        if not green:
            self.rivalries.clear()
            self.rivalry_event = None
            return
        def ident(c):
            return (c['slot'], c['name'], str(c.get('vehicleName') or ''))
        def eligible(c):
            return (active(c) and not c.get('underYellow')
                    and str(c.get('pitState') or '').strip().casefold() in ('', 'none', '0'))
        boards = {cls: {ident(c) for c in cars if eligible(c)}
                  for cls, cars in groups.items()
                  if len({c['position'] for c in cars}) == len(cars)}
        # Forget disconnected/replaced cars, pit interruptions and old stories.
        self.rivalries = {k:v for k,v in self.rivalries.items()
                          if 0 <= now-v[0] <= 1800 and k[0] in boards
                          and set(k[1:]).issubset(boards[k[0]])}
        if not event:
            self.rivalry_event = None
            return
        a,b = event
        k = (a['cls'], *sorted((ident(a), ident(b))))
        if k[0] not in boards or not set(k[1:]).issubset(boards[k[0]]):
            self.rivalry_event = None
            return
        token = (k, ident(a), self.positions.since)
        if token != self.rivalry_event:
            self.rivalry_event = token
            if now != self.positions.since:
                return
            previous = self.rivalries.get(k)
            count = previous[1]+1 if previous and previous[2] != ident(a) else 1
            self.rivalries[k] = (now, count, ident(a))
            if len(self.rivalries) > 256:
                del self.rivalries[min(self.rivalries, key=lambda x:self.rivalries[x][0])]
        entry = self.rivalries.get(k)
        if entry and entry[0] == self.positions.since:
            self.rivalry_count = entry[1]

    def observe_followup(self, session, groups, green, active, event):
        """One bounded follow-up after a confirmed change; no inferred overtakes."""
        now = session['currentEventTime']
        if not green:
            self.followup = None
            return None
        def eligible(c):
            return (active(c) and not c.get('underYellow')
                    and str(c.get('pitState') or '').strip().casefold() in ('', 'none', '0'))
        def ident(c):
            return (c['slot'], c['name'], str(c.get('vehicleName') or ''))
        if event and self.positions.since == now and (self.followup is None or self.followup['at'] != now):
            a, b = event
            gap = class_gap(a, b)
            self.followup = None
            if gap is not None and eligible(a) and eligible(b):
                self.followup = dict(cls=a['cls'], a=ident(a), b=ident(b),
                                     rank=a['rank'], at=now, clock=now, initial=gap,
                                     previous=gap, count=0, shown=None)
        f = self.followup
        if not f:
            return None
        group = groups.get(f['cls'], [])
        i = f['rank']-1
        if (now-f['at'] > 90 or now < f['clock'] or now-f['clock'] > 10
                or len(group) < i+2 or len({c['position'] for c in group}) != len(group)):
            self.followup = None
            return None
        a, b = group[i:i+2]
        gap = class_gap(a,b)
        if (ident(a) != f['a'] or ident(b) != f['b'] or not eligible(a)
                or not eligible(b) or gap is None):
            self.followup = None
            return None
        if now > f['clock']:
            f['count'] = f['count']+1 if gap >= f['initial']+.5 else 0
            f['clock'], f['previous'] = now, gap
        elif abs(gap-f['previous']) > .005:
            self.followup = None
            return None
        if f['shown'] is not None and now-f['shown'] >= 12:
            self.followup = None
            return None
        if now-f['at'] >= 15 and f['count'] >= 2 and gap >= f['initial']+.5:
            return a,b,gap
        return None

    def mark_followup_shown(self, now):
        if self.followup is not None and self.followup['shown'] is None:
            self.followup['shown'] = now

    @staticmethod
    def pair_key(a, b):
        # Driver swaps and slot reuse are not continuous observations.
        return (a['cls'], a['slot'], a['name'], b['slot'], b['name'])

    def confirmed_duel(self, title, ahead, behind, closing):
        # Trust only the final selected pair after three advancing samples.
        history = self.history.get(self.pair_key(ahead, behind), ())
        if len(history) < 3 or history[-1][0] != self.clock:
            return None
        recent = list(history)[-3:]
        if not closing and (recent[-1][0]-recent[0][0] < 6 or any(gap > 1.2 for _, gap in recent)):
            return None
        drivers = sorted((c['slot'], c['name'], str(c.get('vehicleName') or ''))
                         for c in (ahead, behind))
        # Do not key speech on changing gaps, rank, title or running order.
        token = hashlib.sha256(json.dumps([ahead['cls'], drivers]).encode()).hexdigest()
        return (title, token, ahead['name'], ahead['rank'])

    def set_battle_reading_window(self, story):
        # Only lengthen the current window as the live wording evolves.
        self.battle_reading_window = max(self.battle_reading_window, reading_seconds(story))

    def choose(self, session, pairs, green, *, focus=None):
        now = session['currentEventTime']
        key = (session['session'], session['trackName'], session.get('startEventTime'))
        if (not green or self.session != key or self.clock is None
                or now < self.clock or now-self.clock > 10):
            self.reset_trends()
        if not green:
            return None
        self.session = key
        advancing = self.clock is None or now > self.clock
        self.clock = now
        candidates = {}
        present = set()
        for gap, a, b in pairs:
            k = self.pair_key(a,b)
            present.add(k)
            hist = self.history.setdefault(k, deque(maxlen=8))
            if advancing:
                hist.append((now,gap))
            while hist and now-hist[0][0] > 18:
                hist.popleft()
            closing = (advancing and len(hist)>=3 and hist[-1][0]-hist[0][0]>=6
                       and hist[0][1]-gap>=.25
                       and all(y[1]<=x[1]+.05 for x,y in zip(hist,list(hist)[1:])))
            if gap<=1.2 or closing:
                candidates[k]=(gap,a,b,closing)
        self.history = {k:v for k,v in self.history.items() if k in present}
        self.last_shown = {k:v for k,v in self.last_shown.items() if now-v<=120}
        self.class_last_shown = {k:v for k,v in self.class_last_shown.items() if now-v<=120}
        if focus is not None and self.live_identity is not None:
            # A cut to another battle supersedes the old reading window.
            candidates = {k:v for k,v in candidates.items() if focus['slot'] in (k[1], k[3])}
        if not candidates:
            self.current = self.since = None
            return None
        if self.current in candidates and now-self.since<self.battle_reading_window:
            return candidates[self.current]
        # Rotate only among still valid stories. Do not invent novelty.
        alternatives = [k for k in candidates if k!=self.current and now-self.last_shown.get(k,-1e9)>=24]
        if not alternatives and self.current in candidates:
            return candidates[self.current]
        pool = alternatives or list(candidates)
        chosen = min(pool,key=lambda k:(not candidates[k][3],
            self.class_last_shown.get(k[0],-1e9), candidates[k][1]["rank"] != 1,
            candidates[k][0],k))
        # Break close decisions in favour of either participant on camera.
        # Keep the reading window, rotation and closing-trend priority above.
        if focus is not None and focus['slot'] not in (chosen[1], chosen[3]):
            best = candidates[chosen]
            visible = [k for k in pool if candidates[k][3] == best[3]
                       and (candidates[k][1]['rank'] == 1) == (best[1]['rank'] == 1)
                       and candidates[k][0] <= best[0] + .30
                       and focus['slot'] in (k[1], k[3])]
            if visible:
                chosen = min(visible, key=lambda k: (candidates[k][0], k))
        if chosen!=self.current:
            if self.current is not None:
                self.last_shown[self.current]=now
            self.current,self.since=chosen,now
            self.battle_reading_window = 12
        return candidates[chosen]

DEMO_SESSION=dict(session='RACE1',trackName='Le Mans',currentEventTime=5078,gamePhase=5)
DEMO_CARS=[dict(slotId=1,driverName='Daniel Martín',carClass='GT3',position=1,lapsCompleted=24,timeBehindLeader=0,vehicleName='Porsche 911 GT3 R',veFraction=.43,carNumber='46'),dict(slotId=2,driverName='María García',carClass='GT3',position=2,lapsCompleted=24,timeBehindLeader=.42,timeBehindNext=.42,lapsBehindNext=0,vehicleName='Ferrari 296 GT3',veFraction=.38,carNumber='46',focus=True)]
STATE={ 'status':'waiting' }
STAMP=0.0


class NarratorDiagnostics:
    """Send changes to the program journal or keep the standalone JSON snapshot."""
    def __init__(self, path, session_log=None):
        self.path = Path(path)
        self.rows = deque(maxlen=400)
        self.session_log = session_log
        if session_log is None:
            try:
                from .diagnostic_history import DiagnosticHistory
            except ImportError:
                from diagnostic_history import DiagnosticHistory
            self.history = DiagnosticHistory(self.path)
            self.voice_history = DiagnosticHistory(self.path.with_name('narrator_voice.json'), max_bytes=2*1024*1024, keep_files=16)
        self.history_error = None
        self.last_voice = None
        self.voice_history_error = None
        self.last = None
        self.write_error = None
        self.report = (0, None, None)

    def observe_voice(self, voice):
        """Record changes only, separately from the editorial snapshot."""
        state = voice.diagnostic_snapshot()
        signature = json.dumps(state, sort_keys=True)
        if signature == self.last_voice:
            return
        row = dict(state, unix_time=time.time(), schema='pythonlmu.narrator.voice.v1')
        if self.session_log is not None:
            if self.rows:
                # The last sampled shot, not necessarily the shot at audio onset.
                shot = self.rows[-1]
                row['sampled_focus'] = {k: shot[k] for k in ('focus_slot', 'focus', 'status', 'unix_time') if k in shot}
            if self.session_log.record('narrator_voice', **row):
                self.last_voice = signature
            return
        try:
            self.voice_history.append(row)
            self.last_voice = signature
            self.voice_history_error = None
        except OSError as exc:
            error = type(exc).__name__
            if self.voice_history_error != error:
                print(f'Narrator voice history: {error}', flush=True)
            self.voice_history_error = error

    def observe(self, data, elapsed_ms):
        secondary = data.get('secondary')
        secondary = {k: secondary[k] for k in ('title','name','category','rank','metric','detail') if k in secondary} if isinstance(secondary, dict) else None
        weather = data.get('weather') or {}
        forecast = weather.get('forecast') or {}
        affected = weather.get('tyres', ())
        if affected:
            weather = dict(weather, tyres=affected[:3], tyreCount=len(affected))
        # Coarse buckets avoid a disk write for every oscillation of a sensor.
        weather_key = (forecast.get('point'), forecast.get('chance'), forecast.get('minutes'),
                       tuple((t['kind'], t['slot']) for t in affected[:3]), len(affected),
                       weather.get('rain'), weather.get('wetnessTrend'), weather.get('trackTrend'),
                       *(round(weather[k]/step) if k in weather else None
                         for k, step in (('wetness', 5), ('air', 2), ('track', 2), ('wind', 5))))
        signature = (weather_key,) + tuple(data.get(k) for k in ('focus_slot', 'focus', 'scope', 'status', 'title', 'name', 'category', 'rank', 'incident_id', 'incident_event_time', 'reason', 'replay_kind', 'replay_driver', 'metric', 'story')) + (tuple(sorted(secondary.items())) if secondary else None,)
        if signature == self.last and self.write_error is None:
            return
        if signature != self.last:
            self.last = signature
            row = {k: data[k] for k in ('focus_slot', 'focus', 'scope', 'status', 'title', 'name', 'category', 'rank', 'clock', 'story', 'reason', 'incident_id', 'incident_event_time', 'replay_kind', 'replay_driver', 'metric') if k in data}
            if secondary:
                row['secondary'] = secondary
            if weather:
                row['weather'] = dict(weather)
            row['processing_ms'] = round(elapsed_ms, 3)
            row['unix_time'] = time.time()
            if self.session_log is not None:
                if self.session_log.record('narrator_story', **row):
                    self.rows.append(row)
                else:
                    self.last = None  # Retry the current story on the next sample.
                return
            self.rows.append(row)
            try:
                self.history.append(row)
                self.history_error = None
            except OSError as exc:
                error = type(exc).__name__
                if self.history_error != error:
                    print(f'Narrator history: {error}: {self.path.parent}', flush=True)
                self.history_error = error
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps({'schema': 'pythonlmu.narrator.diagnostics.v1',
                                       'events': list(self.rows)}, ensure_ascii=False, indent=2), encoding='utf-8')
            tmp.replace(self.path)
            self.write_error = None
            self.report = (len(self.rows), time.time(), None)
        except OSError as exc:
            # Retry later, without interrupting the broadcast or flooding logs.
            error = type(exc).__name__
            if self.write_error != error:
                print(f'Narrator diagnostics: {error}: {self.path}', flush=True)
            self.write_error = error
            self.report = (self.report[0], self.report[1], error)


def narrator_language(live_voice):
    """Idioma elegido en la configuracion de voz (es por defecto)."""
    try:
        return getattr(live_voice.preferences(), 'language', 'es') if live_voice is not None else 'es'
    except Exception:
        return 'es'


def mark_scope(data):
    """Classify the final story after incident and weather overrides."""
    if data.get('status') != 'live':
        return
    slot = data.get('focus_slot')
    if data['title'] != data.get('_original_title'):
        data.update(_notes=(), _commentary=(), _duel=None, _change_at=None, _participants=())
    if slot is None or data['title'] == 'CAMBIO METEOROLÓGICO':
        data['scope'] = 'general'
    elif slot == data.get('_subject_slot') or any(
            c['slotId'] == slot and c['driverName'].casefold() == clean(data.get('focus')).casefold()
            for c in data.get('_incident_cars', ())):
        data['scope'] = 'focus'
    elif slot in data.get('_participants', ()):
        data['scope'] = 'battle'
    else:
        data['scope'] = 'elsewhere'


def poll(demo,stop,demo_session="race",bridge_port=None, provider=None, diagnostics=None, live_voice=None):
    global STATE,STAMP
    director=StoryDirector()
    started=time.monotonic()
    bridge_identity = None
    incident_news = IncidentNews()
    consequences = IncidentConsequences()
    if diagnostics is None and provider is not None:
        diagnostics = NarratorDiagnostics(SETTINGS.parent / 'logs' / 'narrator_diagnostics.json')
    while not stop.is_set():
        tick_started = time.perf_counter_ns()
        try:
            if demo:
                elapsed=time.monotonic()-started
                gap=max(.35,1.1-.045*elapsed)
                cars=[DEMO_CARS[0],dict(DEMO_CARS[1],timeBehindLeader=gap,timeBehindNext=gap)]
                if elapsed >= 27:
                    cars=[dict(cars[1], position=1, timeBehindLeader=0, timeBehindNext=0),
                          dict(cars[0], position=2, timeBehindLeader=.45, timeBehindNext=.45, lapsBehindNext=0)]
                session = dict(DEMO_SESSION,currentEventTime=5078+elapsed)
                if demo_session == 'energy':
                    # Accelerated illustrative lap boundaries, not real lap times.
                    step = min(3, int(elapsed // 9))
                    cars = [dict(DEMO_CARS[0], veFraction=.70, lapsCompleted=24+step),
                            dict(DEMO_CARS[1], veFraction=.48-.10*step, lapsCompleted=24+step,
                                 timeBehindNext=8.0, timeBehindLeader=8.0)]
                elif demo_session not in ('race', 'replay', 'memory', 'pace', 'strategy'):
                    session['session'] = 'QUALIFY1' if demo_session == 'qualifying' else 'PRACTICE1'
                    cars = [dict(DEMO_CARS[0],bestLapTime=230.1,lastLapTime=230.1),
                            dict(DEMO_CARS[1],bestLapTime=231.2,lastLapTime=231.2)]
                    if elapsed >= 9:
                        cars[1].update(bestLapTime=230.5,lastLapTime=230.5,lapsCompleted=25)
                    if elapsed >= 30:
                        cars[0].update(position=2)
                        cars[1].update(position=1,bestLapTime=229.9,lastLapTime=229.9,lapsCompleted=26)
                # Additional fictitious category for the secondary panel.
                extra = dict(slotId=3,driverName='Thomas Laurent',carClass='Hypercar',position=3,
                             lapsCompleted=24,timeBehindLeader=8.5,veFraction=.12,
                             vehicleName='Hypercar de demostración',bestLapTime=209.4,lastLapTime=210.1)
                cars.append(extra)
                if demo_session == 'memory':
                    # Stable three-car category, with a confirmed net gain after 12 s.
                    cars[-1] = dict(extra, veFraction=.50, position=5)
                    cars += [dict(slotId=4, driverName='Elena Ruiz', carClass='Hypercar',
                                  position=3, lapsCompleted=24, veFraction=.60),
                             dict(slotId=5, driverName='Alex Morgan', carClass='Hypercar',
                                  position=4, lapsCompleted=24, veFraction=.55)]
                    if elapsed >= 12:
                        cars[-3]['position'], cars[-2]['position'], cars[-1]['position'] = 3, 4, 5
                if demo_session == 'strategy':
                    # Fictional visit and accelerated post-exit laps.
                    session['currentEventTime'] = 5078 + elapsed * 2
                    in_pit = 9 <= elapsed < 21
                    step = max(0, int((elapsed-21)//12))
                    cars[-1] = dict(extra, pitting=in_pit, inGarageStall=False,
                                    lapsCompleted=24+step,
                                    veFraction=.12 if elapsed < 21 else max(.35,.85-step*.10))
                if demo_session == 'pace':
                    # Accelerated fictional 24-second lap intervals; not actual LMU lap times.
                    session['currentEventTime'] = 5078 + elapsed * 2
                    step = int(elapsed // 12)
                    cars[-1] = dict(extra, veFraction=.70, lapsCompleted=24+step,
                                    lastLapTime=24.6, timeBehindLeader=5.0,
                                    lapsBehindLeader=0)
                    cars.append(dict(slotId=4, driverName='Elena Ruiz', carClass='Hypercar',
                                     position=4, lapsCompleted=24+step, lastLapTime=24.0,
                                     veFraction=.60, timeBehindNext=max(1.0,8.0-.12*elapsed),
                                     lapsBehindNext=0))
                if demo_session == 'replay' and 9 <= elapsed < 24:
                    director.reset()
                    event = (dict(kind='incident', driver_name='María García', event_time=5085, severity='SEVERE')
                             if elapsed < 18 else dict(kind='manual'))
                    data=build_replay_story(event, demo=True)
                else:
                    data=build_story(session, cars, director)
                    data['status']='demo'
            elif provider is not None or bridge_port is not None:
                identity, session, cars = (decode_snapshot(provider()) if provider is not None else read_bridge(bridge_port))
                bridge_identity = identity
                if session is None:
                    consequences.pause_for_replay(identity[0])
                    director.pause_live(identity[0], replay=True)
                    incident_news.replay(identity[0], cars)
                    data = build_replay_story(cars)
                else:
                    director.begin_live(identity)
                    data = build_story(session, cars, director)
                    if consequences.replay_paused and not director.resumed:
                        consequences.reset()
                    loss = consequences.observe(identity, session, cars)
                    pit = consequences.observe_pits(cars, session['currentEventTime'])
                    event = incident_news.choose(identity, session, cars)
                    if event:
                        director.timed.defer_hidden_story()
                        data = build_incident_story(data, *event)
                        incident_news.extend_reading_window(session['currentEventTime'], reading_seconds(data.get('story')))
                    elif pit and data['title'] not in ('CAMBIO DE LIDERATO', 'CAMBIO DE POSICIÓN'):
                        key, kind, rank = pit
                        car = next(c for c in cars if c.get('slotId', c.get('slotID')) == key[0])
                        name = clean(car.get('driverName'))
                        entry = kind == 'entry'
                        data = dict(data, _subject_slot=key[0], title='BOXES TRAS INCIDENTE' if entry else 'REGRESO A PISTA TRAS INCIDENTE',
                                    name=name, category=key[2], vehicle=clean(car.get('vehicleName')),
                                    rank=f'P{rank}', ve='—', fuel='—', metric='BOXES' if entry else 'EN PISTA',
                                    detail='Estado confirmado por LMU', secondary=None,
                                    story=f'{name} ha entrado en boxes tras el incidente registrado.' if entry else
                                    f'{name} ha regresado a pista tras su visita a boxes posterior al incidente; ocupa P{rank} de {key[2]}.')
                    elif loss and data['title'] not in ('CAMBIO DE LIDERATO', 'CAMBIO DE POSICIÓN'):
                        key, before, after = loss
                        car = next(c for c in cars if c.get('slotId', c.get('slotID')) == key[0])
                        name = clean(car.get('driverName'))
                        data = dict(data, _subject_slot=key[0], title='EVOLUCIÓN TRAS INCIDENTE', name=name,
                                    category=key[2], vehicle=clean(car.get('vehicleName')),
                                    rank=f'P{after}', ve='—', fuel='—', metric=f'P{before} → P{after}',
                                    detail='Clasificación de categoría', secondary=None,
                                    story=f'{name} ha pasado de P{before} a P{after} de {key[2]} desde el incidente registrado.')
                        consequences.mark_shown(key, session['currentEventTime'], after)
            else:
                data=build_story(fetch('sessioninfo'),fetch('standings'),director)
            mark_scope(data)
            # Idioma (Risan Apps): se publica traducido, pero la voz recibe la
            # noticia original (sus reglas usan los titulos en español) y la
            # traduce justo antes de hablar.
            lang = narrator_language(live_voice)
            published = localize(data, lang)
            with LOCK:
                # Speech metadata stays local even if an incident replaces the story.
                STATE,STAMP={k:v for k,v in published.items() if not k.startswith('_')},time.monotonic()
            if PAUSED:
                if live_voice is not None:
                    live_voice.close()  # modo piloto: corta la voz al momento
            elif live_voice is not None:
                live_voice.observe(bridge_identity, dict(data, lang=lang) if lang != 'es' else data)
            if diagnostics:
                diagnostics.observe(data, (time.perf_counter_ns()-tick_started)/1_000_000)
                if live_voice is not None:
                    diagnostics.observe_voice(live_voice)
        except (OSError,ValueError,TypeError,KeyError,RuntimeError) as e:
            if isinstance(e, BridgeUnavailable) and e.instance:
                director.pause_live(e.instance)
                consequences.pause_for_replay(e.instance)
            else:
                director.reset()
                consequences.reset()
            if live_voice is not None:
                live_voice.reset()
            if provider is not None or bridge_port is not None:
                # Explicit bridge mode: never silently switch to direct REST or
                # continue displaying a live story during a known replay.
                bridge_identity = None
                incident_news.suspend()
                with LOCK:
                    STATE,STAMP={'status':'waiting'},0.0
            if diagnostics:
                diagnostics.observe({'status': 'waiting', 'title': type(e).__name__, 'reason': str(e)[:200] if type(e).__name__ == 'BridgeUnavailable' else type(e).__name__}, (time.perf_counter_ns()-tick_started)/1_000_000)
            if diagnostics and live_voice is not None:
                diagnostics.observe_voice(live_voice)
            print('Fuente: lectura no disponible:', type(e).__name__, flush=True)
        stop.wait(3.0)


def voice_output_state(server):
    """Keep the text visible until audio playback has been confirmed."""
    result = dict(output_mode='text', requested_output_mode='text', voice_health='disabled')
    preferences = getattr(server, 'voice_preferences', None)
    if preferences is None:
        return result
    try:
        requested = preferences()
        mode = requested.mode
        if mode not in ('text', 'voice', 'both'):
            return result
        result['requested_output_mode'] = mode
        if mode == 'text':
            return result
        live_voice = getattr(server, 'live_voice', None)
        health = live_voice.output_health(requested) if live_voice is not None else 'starting'
        result['voice_health'] = health
        result['output_mode'] = mode if health == 'ready' else 'text'
    except Exception:
        result['voice_health'] = 'failed'
    return result


@lru_cache(maxsize=1)
def overlay_document():
    """Fingerprint the exact bundled HTML once, for this running process."""
    source = (ROOT / 'banner.html').read_bytes()
    revision = hashlib.sha256(source).hexdigest()[:12]
    body = source.replace(b'__OVERLAY_REVISION__', revision.encode('ascii'))
    return revision, body


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path=self.path.split('?')[0]
        if path == '/audio' and getattr(self.server, 'obs_audio', None) is not None:
            self.send_body(200, 'text/html; charset=utf-8', (ROOT / 'audio.html').read_bytes())
        elif path == '/weather':
            self.send_body(200, 'text/html; charset=utf-8', (ROOT / 'weather.html').read_bytes())
        elif path in ('/','/overlay'):
            self.send_body(200,'text/html; charset=utf-8',overlay_document()[1])
        elif path=='/api/state' and PAUSED:
            self.send_body(200,'application/json',json.dumps({'status':'hidden','settings':read_settings()}).encode())
        elif path=='/api/state':
            with LOCK:
                data=STATE.copy()
                age=time.monotonic()-STAMP
                if STAMP and age>12:
                    data={'status':'waiting'}
                elif STAMP and age>6:
                    if data.get('status') in ('replay', 'demo_replay'):
                        data={'status':'waiting'}
                    else:
                        data['status']='stale'
                        data.pop('secondary',None)
                        data.pop('weather',None)
                data['settings']=read_settings()
                data['source']=getattr(self.server, 'source_mode', 'unknown')
            data['overlay_revision'] = overlay_document()[0]
            data.update(voice_output_state(self.server))
            self.send_body(200,'application/json',json.dumps(data,ensure_ascii=False).encode())
        else:
            self.send_body(404,'text/plain',b'Not found')
    def do_POST(self):
        if self.path == '/api/audio' and getattr(self.server, 'obs_audio', None) is not None:
            try:
                return self.server.obs_audio.handle(self)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return
        if self.path!='/api/settings' or self.headers.get('Origin') not in ('http://127.0.0.1:8765','http://localhost:8765'):
            self.send_body(403,'text/plain',b'Forbidden');return
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=4096: raise ValueError('length')
            data=settings(json.loads(self.rfile.read(n)))
            with LOCK:
                tmp=SETTINGS.with_suffix('.tmp')
                tmp.write_text(json.dumps(data,indent=2),encoding='utf-8')
                tmp.replace(SETTINGS)
            self.send_body(200,'application/json',json.dumps(data).encode())
        except (OSError,ValueError):
            self.send_body(400,'text/plain',b'Cannot save settings')
    def send_body(self,code,content_type,body):
        self.send_response(code)
        self.send_header('Content-Type',content_type)
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers();self.wfile.write(body)
    def log_message(self,*args): pass


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--live',action='store_true',help='Leer LMU en puerto 6397; por defecto demostración')
    source.add_argument('--bridge', action='store_true', help='Leer solo la interfaz local de PythonLMU')
    parser.add_argument('--bridge-port', type=int, default=8081)
    parser.add_argument('--demo-session',choices=('race','practice','qualifying','energy','replay','memory','pace','strategy'),default='race')
    args=parser.parse_args()
    if not 1 <= args.bridge_port <= 65535:
        parser.error('Puerto de PythonLMU incorrecto')
    server=ThreadingHTTPServer((os.environ.get('LMU_NARRATOR_HOST','127.0.0.1'),8765),Handler)
    server.source_mode = 'bridge' if args.bridge else 'direct' if args.live else 'demo'
    stop=threading.Event()
    thread=threading.Thread(target=poll,args=(not (args.live or args.bridge),stop,args.demo_session,args.bridge_port if args.bridge else None),daemon=True)
    thread.start()
    print('NarradorLMU 0.18 — '+('PythonLMU local' if args.bridge else 'LMU real' if args.live else 'DEMO ficticia'))
    print('Configuración: http://127.0.0.1:8765/')
    print('OBS: http://127.0.0.1:8765/overlay')
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:stop.set();server.server_close();thread.join(timeout=7)

if __name__=='__main__':main()

