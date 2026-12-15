"""Visual incident news from the optional, read-only PythonLMU bridge."""
from collections import deque
import math


def finite(v):
    return type(v) in (int, float) and math.isfinite(v)


def validated_incidents(value, now):
    if not isinstance(value, list) or not finite(now):
        return []
    out = []
    for row in value[:100]:
        if not isinstance(row, dict):
            continue
        ident, name, slot, et = (row.get(k) for k in ('eventId','driverName','slotId','eventTime'))
        if (not isinstance(ident,str) or not 1 <= len(ident) <= 128
                or not isinstance(name,str) or not name.strip() or len(name)>200
                or type(slot) is not int or slot < 0 or not finite(et)
                or not 0 <= now-et <= 30
                or row.get('source') not in ('SHM','REST+SHM','REST+damage')
                or row.get('severity') not in ('LIGHT','MODERATE','SEVERE','CRITICAL')
                or type(row.get('severityEstimated')) is not bool):
            continue
        out.append(dict(eventId=ident,driverName=' '.join(name.split()),slotId=slot,
                        eventTime=et,severity=row['severity'],
                        severityEstimated=row['severityEstimated'] or row['source']=='REST+damage',
                        source=row['source']))
    return out[-20:]


class IncidentNews:
    def __init__(self):
        self.identity = None
        self.seen = deque(maxlen=256)
        self.replayed = deque(maxlen=64)
        self.current = None
        self.until = 0
        self.clock = None

    def extend_reading_window(self, now, seconds):
        if self.current is not None and finite(now):
            self.until = max(self.until, self.started + min(20, max(9, seconds)))

    def suspend(self):
        self.current = None

    def replay(self, instance, replay):
        self.suspend()
        name, et = replay.get('driver_name'), replay.get('event_time')
        if replay.get('kind') == 'incident' and isinstance(name,str) and name.strip() and finite(et):
            item = (instance, name.strip().casefold(), et)
            if item not in self.replayed:
                self.replayed.append(item)

    def choose(self, identity, session, cars):
        now = session.get('currentEventTime')
        if not finite(now):
            self.suspend()
            return None
        if self.identity != identity or (self.clock is not None and now < self.clock-1):
            if self.identity is not None and self.identity != identity:
                self.replayed.clear()
            self.identity = identity
            self.seen.clear()
            self.suspend()
        self.clock = now
        rows = validated_incidents(session.get('_bridge_incidents'),now)
        matching = []
        for row in rows:
            matches = [c for c in cars if isinstance(c,dict) and c.get('slotId',c.get('slotID'))==row['slotId']]
            if len(matches)!=1 or not isinstance(matches[0].get('driverName'),str) or matches[0]['driverName'].strip().casefold()!=row['driverName'].casefold():
                continue
            matching.append((row,matches[0]))
        if self.current and now < self.until:
            for row,car in matching:
                if row['eventId']==self.current:
                    return row,car
        self.suspend()
        def unseen(row):
            return (not any(row['eventId']==i or (row['slotId']==s and row['driverName'].casefold()==n and abs(row['eventTime']-t)<=5)
                            for i,s,n,t in self.seen)
                    and not any(identity[0]==instance and row['driverName'].casefold()==name and abs(row['eventTime']-et)<=5
                                for instance,name,et in self.replayed))
        options=[(r,c) for r,c in matching if unseen(r)]
        if not options:
            return None
        row,car=max(options,key=lambda pair: ((0 if pair[0]['severityEstimated'] else ('LIGHT','MODERATE','SEVERE','CRITICAL').index(pair[0]['severity'])),pair[0]['eventTime']))
        self.seen.append((row['eventId'],row['slotId'],row['driverName'].casefold(),row['eventTime']))
        self.current=row['eventId']
        self.started=now
        self.until=now+9
        return row,car


class IncidentConsequences:
    """Compare confirmed live class ranks before and after a validated incident."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.key = self.clock = None
        self.replay_paused = False
        self.history = deque(maxlen=32)
        self.pending = {}
        self.seen = deque(maxlen=256)
        self.pit_events = {}

    def pause_for_replay(self, instance):
        """Freeze only already validated incident baselines, never replay standings."""
        if self.key is None or self.key[0][0] != instance:
            self.reset()
            return
        if not self.replay_paused:
            self.history.clear()
            for item in self.pit_events.values():
                item['candidate'] = None
                item['phase'] = None
                item['news'] = None
            for item in self.pending.values():
                item['candidate'] = None
            self.replay_paused = True

    @staticmethod
    def board(cars):
        groups = {}
        slots = set()
        positions = set()
        for c in cars:
            slot = c.get('slotId', c.get('slotID'))
            name, cls, pos = c.get('driverName'), c.get('carClass'), c.get('position')
            if (type(slot) is not int or slot < 0 or slot in slots
                    or not isinstance(name, str) or not name.strip()
                    or not isinstance(cls, str) or not cls.strip()
                    or not finite(pos) or pos < 1 or int(pos) != pos or pos in positions
                    or c.get('disconnected') or c.get('suspended')):
                return {}
            slots.add(slot)
            positions.add(pos)
            ident = (slot, ' '.join(name.split()).casefold(), cls, str(c.get('vehicleName') or ''))
            groups.setdefault(cls, []).append((pos, ident))
        return {ident: (rank, frozenset(i for _, i in group))
                for group in groups.values()
                for rank, (_, ident) in enumerate(sorted(group), 1)}

    def observe(self, identity, session, cars):
        now = session.get('currentEventTime')
        key = (identity, session.get('session'), session.get('trackName'), session.get('startEventTime'))
        if (not finite(now) or not str(session.get('session', '')).upper().startswith('RACE')
                or session.get('gamePhase') != 5
                or str(session.get('yellowFlagState', '')).strip().casefold() not in ('', 'none', '0')
                or any(c.get('underYellow') for c in cars)):
            self.reset()
            return None
        allowed_gap = 90 if self.replay_paused else 10
        if key != self.key or self.clock is None or now < self.clock or now-self.clock > allowed_gap:
            self.reset()
        self.replay_paused = False
        self.key = key
        board = self.board(cars)
        if not board or len(board) > 256:
            self.reset()
            return None
        if self.clock == now:
            if self.history and board != self.history[-1][1]:
                self.reset()
            return None
        self.clock = now
        for row in validated_incidents(session.get('_bridge_incidents'), now):
            eid, et = row['eventId'], row['eventTime']
            if eid in self.seen:
                continue
            self.seen.append(eid)
            matches = [k for k in board if k[:2] == (row['slotId'], row['driverName'].casefold())]
            if len(matches) != 1:
                continue
            k = matches[0]
            before = [(t, b[k]) for t,b in self.history if 0 < et-t <= 9 and k in b]
            if len(before) < 2 or before[-1][1] != before[-2][1]:
                continue
            rank, roster = before[-1][1]
            if board[k][1] == roster:
                self.pending[k] = dict(at=et, rank=rank, roster=roster, candidate=None, shown=None)
                self.pit_events[k] = dict(at=et, candidate=None, phase=None, news=None, entered=False)
        self.history.append((now, board))
        result = None
        for k, item in list(self.pending.items()):
            if (now-item['at'] > 120 or k not in board or board[k][1] != item['roster']
                    or (item['shown'] is not None and now-item['shown'] >= 12)):
                del self.pending[k]
                continue
            rank = board[k][0]
            confirmed = item['candidate'] == rank
            item['candidate'] = rank
            if (confirmed and now-item['at'] >= 12 and rank > item['rank']
                    and (item['shown'] is None or item['shown_rank'] == rank)):
                if result is None:
                    result = (k, item['rank'], rank)
            elif item['shown'] is not None:
                del self.pending[k]
        return result

    def mark_shown(self, key, now, rank):
        item = self.pending.get(key)
        if item is not None and item['shown'] is None:
            item['shown'], item['shown_rank'] = now, rank

    def observe_pits(self, cars, now):
        """Two advancing live observations per transition; no repair inference."""
        if self.clock != now or not self.history or self.history[-1][0] != now:
            return None
        board = self.history[-1][1]
        by_slot = {c.get('slotId', c.get('slotID')): c for c in cars}
        options = []
        for k, item in list(self.pit_events.items()):
            c = by_slot.get(k[0], {})
            pit = c.get('pitting')
            if (k not in board or now-item['at'] > 600 or type(pit) is not bool
                    or c.get('inGarageStall') is not False
                    or str(c.get('finishStatus') or '').strip().casefold()
                    in ('dnf','dq','dsq','retired','finished')):
                del self.pit_events[k]
                continue
            if item.get('clock') == now:
                continue
            item['clock'] = now
            if item['candidate'] != pit:
                item['candidate'], item['news'] = pit, None
                continue
            if item['phase'] != pit:
                previous = item['phase']
                item['phase'] = pit
                if pit and previous is False and not item['entered']:
                    item['entered'] = True
                    item['news'] = ('entry', now)
                elif not pit and previous is True and item['entered']:
                    item['news'] = ('exit', now)
            if item['news'] and now-item['news'][1] < 12:
                options.append((k, item['news'][0], board[k][0]))
        return options[0] if options else None
