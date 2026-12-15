"""Conservative observations of completed timed laps, not forecasts."""
import math


def valid_time(value):
    return type(value) in (int, float) and math.isfinite(value) and 0 < value < 86400


def lap_count(value):
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value < 100000 and int(value) == value


def fmt_lap(value):
    ms = round(value * 1000)
    minutes, rest = divmod(ms, 60000)
    seconds, millis = divmod(rest, 1000)
    return f'{minutes}:{seconds:02d},{millis:03d}'


class TimedNews:
    def __init__(self):
        self.reset()

    def reset(self):
        self.key = self.clock = self.current = self.since = None
        self.previous = {}
        self.pending = []
        self.improvements = {}
        self.backlog = []
        self.current_origin = None
        self.reading_window = 12

    def defer_hidden_story(self):
        """Return an interrupted, still-valid timed story to the bounded queue."""
        if self.current is None or self.clock is None:
            return
        event = self.current
        # Preserve its original presentation timestamp to bound the interruption.
        stamp = self.current_origin if self.current_origin is not None else self.since
        if not any(existing == event for _, existing in self.backlog):
            self.backlog.append((stamp, event))
        self.current = self.since = None
        self.reading_window = 12

    def extend_reading_window(self, seconds):
        if self.current is not None:
            self.reading_window = max(self.reading_window, min(20, seconds))

    def observe(self, session, groups, enabled):
        now = session['currentEventTime']
        key = (session['session'], session['trackName'], session.get('startEventTime'))
        if (not enabled or self.key != key or self.clock is None or now < self.clock or now-self.clock > 10):
            self.reset()
        if not enabled:
            return None
        self.key = key
        boards = {}
        for cls, cars in groups.items():
            rows = {}
            for car in cars:
                ident = (car['slot'], car['name'])
                best, last, lap = (car.get(k) for k in ('bestLapTime','lastLapTime','lapsCompleted'))
                # Explicit zero is an unclassified car. Missing/invalid times
                # are unknown and must not establish a category record.
                known = valid_time(best) or (type(best) in (int,float) and best == 0)
                eligible = (lap_count(lap) and not any(car.get(k) for k in ('pitting','inGarageStall','disconnected','suspended','underYellow'))
                            and str(car.get('pitState') or '').strip().casefold() in ('','none','0'))
                rows[ident] = (best if known else None, lap if lap_count(lap) else None,
                               last if valid_time(last) else None, eligible, car)
            boards[cls] = rows

        def resolve(event):
            cls, ident, best, lap, kind, old_best, old_rank, roster = event
            rows = boards.get(cls,{})
            if frozenset(rows) != roster or ident not in rows:
                return None
            current, current_lap, last, eligible, car = rows[ident]
            if current != best or current_lap != lap or not eligible or last is None or abs(last-best) > .005:
                return None
            valid = [r[0] for r in rows.values() if valid_time(r[0])]
            rank = 1+sum(v < best for v in valid)
            complete = all(r[0] is not None for r in rows.values())
            unique = sum(v == best for v in valid)==1
            # A class record or provisional position must still be true now.
            if kind == 'class_best' and not (complete and unique and rank == 1 and car['rank']==1):
                kind = 'personal' if old_best else 'first'
            if kind == 'grid_gain' and not (complete and unique and rank < old_rank and car['rank']==rank):
                kind = 'personal'
            gap_to_best = None
            if complete and unique and car['rank'] == rank and rank > 1 and valid:
                gap = best - min(valid)
                if gap >= .001:
                    gap_to_best = gap
            lead_margin = None
            if kind == 'class_best' and complete and unique and rank == 1 and len(valid) >= 2:
                margin = sorted(valid)[1] - best
                if margin >= .001:
                    lead_margin = margin
            return dict(subject=car,kind=kind,best=best,old_best=old_best,old_rank=old_rank,
                        gap_to_best=gap_to_best, lead_margin=lead_margin,
                        progression=self.improvements.get((cls, ident)))

        if self.current and (now-self.since>=self.reading_window or not resolve(self.current)):
            self.current = self.since = None
            self.reading_window = 12
        if now == self.clock:
            self.pending = [e for e in self.pending if resolve(e)]
            self.backlog = [(stamp,e) for stamp,e in self.backlog if resolve(e)]
            return resolve(self.current) if self.current else None
        confirmed = [e for e in self.pending if resolve(e)]
        # Consecutive confirmed personal bests, never inferred from skipped laps.
        for key_id, (_, end_lap, end_best, _) in list(self.improvements.items()):
            cls, ident = key_id
            row = boards.get(cls, {}).get(ident)
            if (row is None or not row[3] or row[1] is None or row[1] < end_lap
                    or row[1] > end_lap + 1):
                del self.improvements[key_id]
        for cls, ident, best, lap, kind, old_best, old_rank, roster in confirmed:
            key_id = (cls, ident)
            prior = self.improvements.get(key_id)
            if valid_time(old_best):
                if prior and prior[1] == lap-1 and prior[2] == old_best:
                    self.improvements[key_id] = (prior[0], lap, best, prior[3]+1)
                else:
                    self.improvements[key_id] = (old_best, lap, best, 1)
            else:
                self.improvements.pop(key_id, None)
        pending = []
        for cls, rows in boards.items():
            old = self.previous.get(cls,{})
            if frozenset(rows)!=frozenset(old):
                continue
            old_times = [r[0] for r in old.values() if valid_time(r[0])]
            new_times = [r[0] for r in rows.values() if valid_time(r[0])]
            complete = all(r[0] is not None for r in rows.values()) and all(r[0] is not None for r in old.values())
            for ident,(best,lap,last,eligible,car) in rows.items():
                previous,previous_lap,_,was_eligible,_ = old[ident]
                if (not valid_time(best) or previous is None or not eligible or not was_eligible
                        or previous_lap is None or lap != previous_lap+1 or last is None or abs(last-best)>.005):
                    continue
                if previous != 0 and previous-best < .001:
                    continue
                old_rank = 1+sum(t<previous for t in old_times) if previous else None
                rank = 1+sum(t<best for t in new_times)
                kind = 'personal' if previous else 'first'
                if complete and old_times and min(old_times)-best>=.001 and rank==1 and new_times.count(best)==1 and car['rank']==1:
                    kind='class_best'
                elif (key[0].upper().startswith('QUAL') and complete and old_rank is not None
                      and old_times.count(previous)==1 and new_times.count(best)==1 and rank<old_rank and car['rank']==rank):
                    kind='grid_gain'
                pending.append((cls,ident,best,lap,kind,previous,old_rank,frozenset(rows)))
        self.previous = {cls:{ident:row[:4]+(None,) for ident,row in rows.items()} for cls,rows in boards.items()}
        self.pending = pending
        self.clock = now
        priority={'class_best':0,'grid_gain':1,'personal':2,'first':3}
        # Keep unseen, still-valid news briefly. Never requeue a displayed item.
        self.backlog = [(stamp,e) for stamp,e in self.backlog
                        if now-stamp <= 30 and resolve(e)]
        for e in confirmed:
            if e != self.current and not any(existing == e for _,existing in self.backlog):
                self.backlog.append((now,e))
        self.backlog.sort(key=lambda item:(priority[resolve(item[1])['kind']],
                                          item[0],item[1][0],item[1][1]))
        self.backlog = self.backlog[:32]
        if self.backlog:
            origin, chosen = self.backlog[0]
            # Keep current valid news, unless a higher-priority event arrives.
            if self.current is None or priority[resolve(chosen)['kind']] < priority[resolve(self.current)['kind']]:
                self.backlog.pop(0)
                self.current,self.since=chosen,now
                self.current_origin = origin
                self.reading_window = 12
        return resolve(self.current) if self.current else None
