"""Independent, read-only secondary facts from the same validated frame."""
import math
from .race_gap import race_gap
from .timed_news import fmt_lap
from .sporting_memory import identity
from .resources import resource_fraction
from .driver_status import terminal_status


def numeric(v):
    return type(v) in (int, float) and math.isfinite(v)


def gap_text(v):
    return f'{v:.2f}'.replace('.', ',') + ' s'


def same_lap(a,b):
    x,y=a.get('lapsCompleted'),b.get('lapsCompleted')
    return numeric(x) and numeric(y) and x == y and x >= 0 and int(x)==x


def class_gap(a,b):
    return race_gap(a.get('position'), b.get('position'), a.get('lapsCompleted'), b.get('lapsCompleted'),
                    b.get('lapsBehindNext'), b.get('timeBehindNext'),
                    a.get('lapsBehindLeader'), b.get('lapsBehindLeader'),
                    a.get('timeBehindLeader'), b.get('timeBehindLeader'))


class SecondaryNews:
    """Rotate valid facts; never hold an invalid or overlapping subject."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.session=self.clock=self.current=self.since=None
        self.last={}
        self.waiting={}
        self.category_last={}
        self.seen_events={}
        self.last_content={}

    def choose(self, session, groups, subject, excluded, active, race, timed, memory=None, pace=(), pits=(), summaries=(), primary_title=""):
        now=session['currentEventTime']
        key=(session['session'],session['trackName'],session.get('startEventTime'))
        if self.session!=key or self.clock is None or now<self.clock or now-self.clock>10:
            self.reset()
        self.session,self.clock=key,now
        if not (race or timed) or session.get('gamePhase')!=5 or str(session.get('yellowFlagState','')).strip().casefold() not in ('','none','0'):
            self.reset()
            return None
        candidates={}
        def add(kind,c,title,metric,detail,priority,others=(),event_at=None):
            if any(x['slot'] in excluded for x in (c,*others)):
                return
            if c.get('disconnected') or c.get('suspended') or c.get('underYellow') or terminal_status(c.get('finishStatus')):
                return
            k=(kind,c['cls'],identity(c),tuple(identity(x) for x in others),event_at if event_at is not None else -1)
            if kind in ('pit_entry','pit_exit') and k in self.seen_events and k != self.current:
                return
            candidates[k]=(priority,c['cls']!=subject['cls'],dict(title=title,name=c['name'],category=c['cls'],rank=f'P{c["rank"]}',metric=metric,detail=detail))
        for group in groups.values():
            leader=group[0]
            for c in group:
                if race and c.get('pitting') is True and not c.get('inGarageStall') and not c.get('disconnected') and not c.get('suspended'):
                    add('pit',c,'EN BOXES','BOXES','Estado actual comunicado por LMU',0)
                if not active(c) or c.get('underYellow'):
                    continue
                if race:
                    history = (memory or {}).get(identity(c))
                    if history and not any(e['kind']=='top_gain' and identity(e['subject'])==identity(c) for e in summaries):
                        add('gain',c,'PROGRESO EN CATEGORÍA',f'+{history["gain"]} plazas',
                            f'P{history["initial"]} → P{history["current"]} desde el seguimiento',1)
                    ve=resource_fraction(c, 've')
                    if numeric(ve) and 0<=ve<=.20:
                        add('energy',c,'ENERGÍA VIRTUAL',f'{ve*100:.0f} %','VE restante · sin estimar parada',1)
                    fuel=resource_fraction(c, 'fuel')
                    if fuel is not None and fuel <= .20:
                        add('fuel',c,'COMBUSTIBLE',f'{fuel*100:.0f} %','Combustible restante · sin estimar parada',1)
                    if c is leader:
                        if len(group)>1 and active(group[1]) and not group[1].get('underYellow'):
                            rival=group[1]; gap=class_gap(c,rival)
                            if gap is not None:
                                add('lead_gap',c,'VENTAJA DE CATEGORÍA',gap_text(gap),f'Sobre {rival["name"]} (P2)',2,(rival,))
                        add('leader',c,'LÍDER DE CATEGORÍA','P1','Posición actual de categoría',4)
                else:
                    best=c.get('bestLapTime')
                    if numeric(best) and best>0:
                        times=[x['bestLapTime'] for x in group if not x.get('disconnected') and not x.get('suspended') and numeric(x.get('bestLapTime')) and x['bestLapTime']>0]
                        top=min(times)
                        if best-top>=.001:
                            add('timed_gap',c,'DIFERENCIA AL MEJOR','+'+gap_text(best-top),'Respecto al mejor tiempo de categoría',2)
                        else:
                            add('best',c,'MEJOR TIEMPO DE CATEGORÍA',fmt_lap(best),'Mejor tiempo registrado en la sesión',2)
                laps=c.get('lapsCompleted')
                if numeric(laps) and laps>0 and int(laps)==laps:
                    add('laps',c,'VUELTAS COMPLETADAS',str(int(laps)),'Total en esta sesión',5)
        for event in pace:
            c, rival = event['subject'], event['rival']
            if event['kind']=='pace':
                add('pace', c, 'RITMO COMPARADO', gap_text(event['value'])+'/v',
                    f'Más rápido que {rival["name"]} · mediana de 3 vueltas', 1, (rival,))
            elif event['kind']=='closing':
                add('closing', c, 'RECORTA DISTANCIAS', '−'+gap_text(event['value']),
                    f'A {gap_text(event["gap"])} de {rival["name"]} · en {event["seconds"]} s', 1, (rival,))
        for event in pits:
            c = event['subject']
            kind = event['kind']
            if kind == 'entry':
                add('pit_entry',c,'ENTRADA EN BOXES','BOXES','Entrada observada y confirmada',-2,event_at=event['at'])
            elif kind == 'exit':
                ve = resource_fraction(c, 've')
                fuel = resource_fraction(c, 'fuel')
                detail = (f'VE actual: {ve*100:.0f} %' if ve is not None else
                          f'Combustible actual: {fuel*100:.0f} %' if fuel is not None else
                          'Regreso a pista confirmado')
                add('pit_exit',c,'REGRESO A PISTA','EN PISTA',detail,-2,event_at=event['at'])
            elif kind == 'stint':
                seconds = event['seconds']
                laps = event['laps']
                add('stint',c,'STINT OBSERVADO',f'{laps} '+('vuelta' if laps==1 else 'vueltas'),
                    f'Completas · {seconds//60}:{seconds%60:02d} desde regreso confirmado',2)
            elif kind == 'visits':
                visits = event['visits']
                add('pit_visits',c,'VISITAS A BOXES',str(visits),'Entradas confirmadas desde seguimiento',3)
        for event in summaries:
            c, kind, value = event['subject'], event['kind'], event['value']
            if kind == 'lead_changes':
                add(kind,c,'EVOLUCIÓN DEL LIDERATO',str(value),'Cambios confirmados desde el seguimiento',3)
            elif kind == 'lead_tenure':
                add(kind,c,'LIDERATO OBSERVADO',f'{value//60}:{value%60:02d}', 'Desde la confirmación como P1',3)
            elif kind == 'top_gain':
                add(kind,c,'MAYOR PROGRESO DE CATEGORÍA',f'+{value} plazas',
                    f'P{event["initial"]} → P{event["current"]} desde el seguimiento',2)
        # Keep transition IDs even while excluded by the primary panel. A new
        # visit by the same car is a different fact, not a recycled headline.
        self.seen_events={k:t for k,t in self.seen_events.items() if now-t<=120}
        self.last={k:t for k,t in self.last.items() if now-t<=120}
        self.last_content={k:v for k,v in self.last_content.items() if now-v[1]<=90}
        self.category_last={k:t for k,t in self.category_last.items() if now-t<=120}
        self.waiting={k:self.waiting.get(k,now) for k in candidates}
        if not candidates:
            self.current=self.since=None
            return None

        def fact(k):
            info=candidates[k][2]
            return (info['metric'],info['rank'],info['detail'])

        def show(k):
            if k != self.current:
                if self.current is not None:
                    self.last[self.current]=now
                self.current,self.since=k,now
                self.waiting[k]=now
            self.category_last[k[1]]=now
            if timed and not race and k[0] in ('best','timed_gap','laps'):
                self.last_content[k]=(fact(k),now)
            if k[0] in ('pit_entry','pit_exit'):
                self.seen_events[k]=now
            return candidates[k][2]

        urgent=[k for k in candidates if k[0] in ('pit_entry','pit_exit')
                and k!=self.current and k not in self.seen_events]
        # Under simultaneous pit activity, shorten only the transition hold.
        # Preserve readability and give unseen events priority before expiry.
        if urgent and (self.current not in candidates or self.current[0] not in ('pit_entry','pit_exit')
                       or (len(urgent)>=2 and now-self.since>=6)):
            return show(min(urgent, key=lambda k: (candidates[k][2]['rank'] not in ('P1', 'P2', 'P3'),
                                                  k[-1], not candidates[k][1], k)))
        if self.current in candidates and now-self.since<12:
            return show(self.current)
        options=[k for k in candidates if k!=self.current and now-self.last.get(k,-1e9)>=24]
        if not options and self.current in candidates:
            return show(self.current)
        pool=options or list(candidates)
        # Prefer sporting relevance, but give facts waiting 24s or more an
        # increasing advantage. Recency and category coverage break ties.
        def rank(k):
            priority, different_class, info = candidates[k]
            age = now - self.waiting[k]
            # Avoid two panels telling the same type of story when another
            # reasonably relevant option is available. Urgency stays intact.
            same_theme = ((k[0]=='closing' and primary_title=='RECORTA DISTANCIAS')
                          or (k[0]=='energy' and primary_title=='ESTRATEGIA ENERGÉTICA')
                          or (k[0] in ('best','timed_gap') and primary_title=='MEJOR VUELTA DE CATEGORÍA'))
            penalty = 1 if same_theme else 0
            # A recently displayed, unchanged timed fact is less informative
            # than a comparable new one. It remains eligible as a fallback.
            previous = self.last_content.get(k)
            stale = 2 if timed and not race and previous and previous[0]==fact(k) else 0
            return (priority + penalty + stale - min(8,int(age//24)),
                    penalty + stale, not different_class, self.category_last.get(k[1],-1e9),
                    self.last.get(k,-1e9),k)
        return show(min(pool,key=rank))

