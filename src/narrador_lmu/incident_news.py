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
        self.until=now+9
        return row,car
