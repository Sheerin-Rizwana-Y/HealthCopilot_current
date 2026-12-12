"""Pure, version-aware local-calendar scheduling and confirmed-day summaries."""
import hashlib
import json
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from fastapi import HTTPException

MAX_DAYS = 3660
MAX_OCCURRENCES = 20000

def instant(value):
    if isinstance(value, str): value = datetime.fromisoformat(value)
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)

def identity(medication_id, version, scheduled_at, prn=False):
    return hashlib.sha256(json.dumps([medication_id, version, instant(scheduled_at).isoformat(), 'prn' if prn else 'scheduled']).encode()).hexdigest()

def local_instant(day, clock, zone):
    # DST overlap uses the first occurrence; gaps move forward by the DST gap.
    local = datetime.combine(day, time.fromisoformat(clock)).replace(tzinfo=zone, fold=0)
    return local.astimezone(timezone.utc)

def applicable(row, now):
    if row['status'] != 'active': return row['status']
    day = now.astimezone(ZoneInfo(row['schedule']['timezone'])).date()
    if day < date.fromisoformat(row['start_date']): return 'upcoming'
    if row['end_date'] and day > date.fromisoformat(row['end_date']): return 'completed'
    return 'active'

def occurrences(row, start, end):
    if end < start or (end-start).days >= MAX_DAYS:
        raise HTTPException(422, 'Schedule window must be ordered and at most 3660 days; no partial statistics returned')
    result = []
    history = row['history']
    for i, event in enumerate(history):
        snap = event['snapshot']
        if snap['status'] != 'active' or snap['schedule']['kind'] == 'as_needed': continue
        schedule = snap['schedule']
        zone = ZoneInfo(schedule['timezone'])
        lower = instant(snap['effective_at'])
        upper = instant(history[i+1]['snapshot']['effective_at']) if i+1 < len(history) else None
        anchor = date.fromisoformat(snap['start_date'])
        day = max(start, anchor, lower.astimezone(zone).date())
        finish = min(end, date.fromisoformat(snap['end_date']) if snap['end_date'] else end)
        while day <= finish:
            kind = schedule['kind']
            selected = (kind == 'daily' or (kind in {'weekly', 'weekdays'} and day.weekday() in schedule['weekdays'])
                or (kind == 'interval' and (day-anchor).days % schedule['interval_days'] == 0))
            if selected:
                for clock in schedule['times']:
                    at = local_instant(day, clock, zone)
                    if at < lower or (upper and at >= upper): continue
                    oid = identity(row['medication_id'], snap['version'], at)
                    # Two wall times may map to the same instant during a DST gap.
                    if any(x['occurrence_id'] == oid for x in result[-24:]): continue
                    result.append({'occurrence_id': oid, 'patient_id': row['patient_id'], 'medication_id': row['medication_id'],
                        'medication_version': snap['version'], 'scheduled_at': at.isoformat(), 'local_date': day.isoformat(),
                        'timezone': schedule['timezone'], 'medication_snapshot': snap})
                    if len(result) > MAX_OCCURRENCES: raise HTTPException(422, 'Occurrence capacity exceeded; narrow query; no partial statistics returned')
            day += timedelta(days=1)
    return sorted(result, key=lambda x: (x['scheduled_at'], x['occurrence_id']))

def outcomes(row, items, now):
    result = []
    for item in items:
        report = row['adherence'].get(item['occurrence_id'])
        result.append({**item, 'status': report['status'] if report else 'not_recorded',
            'due': instant(item['scheduled_at']) <= now, 'adherence_id': report['adherence_id'] if report else None,
            'adherence_version': report['version'] if report else 0})
    return result

def summarize(row, now):
    """Entire course, never a truncated streak. Limits fail explicitly."""
    today = now.astimezone(ZoneInfo(row['schedule']['timezone'])).date()
    start = date.fromisoformat(row['start_date'])
    items = outcomes(row, occurrences(row, min(start, today), today), now)
    days = {}
    counts = {s: 0 for s in ['taken', 'missed', 'skipped', 'refused', 'not_recorded']}
    for item in items:
        if item['due']: counts[item['status']] += 1
        days.setdefault(item['local_date'], []).append(item)
    streak = []
    historical = []
    latest_missed = None
    previous = None
    for day, doses in sorted(days.items()):
        interrupted = any(x['status'] in {'taken', 'skipped', 'refused'} for x in doses)
        if any(not x['due'] for x in doses) and not interrupted: continue  # An unfinished unknown day remains pending.
        confirmed = all(x['status'] == 'missed' for x in doses)
        daily = all(x['medication_snapshot']['schedule']['kind'] == 'daily' for x in doses)
        if confirmed:
            latest_missed = day
            # Preserve consecutive scheduled-day tracking; calendar gaps block daily eligibility.
            streak.append({'date': day, 'daily': daily, 'calendar_contiguous': previous is None or (date.fromisoformat(day)-date.fromisoformat(previous)).days == 1})
        elif streak:
            historical.append(streak)
            streak = []
        previous = day
    all_streaks = historical + ([streak] if streak else [])
    daily_eligible = (row['schedule']['kind'] == 'daily' and len(streak) >= 4 and all(x['daily'] for x in streak)
        and all(x['calendar_contiguous'] for x in streak[1:]) and applicable(row, now) == 'active')
    event_id = hashlib.sha256(json.dumps([row['patient_id'], row['medication_id'], streak[0]['date'], 'four-confirmed-daily-days-v1']).encode()).hexdigest() if daily_eligible else None
    taken = [a['actual_at'] for a in row['adherence'].values() if a['status'] == 'taken']
    recorded = {state: sum(a['status'] == state for a in row['adherence'].values()) for state in ['taken', 'missed', 'skipped', 'refused']}
    return {'patient_id': row['patient_id'], 'medication_id': row['medication_id'], 'medication_version': row['version'],
        'applicability': applicable(row, now), 'as_of': now.isoformat(), 'counts_due_scheduled': counts, 'counts_recorded_all': recorded,
        'confirmed_missed_scheduled_days': len(streak), 'streak_start_date': streak[0]['date'] if streak else None,
        'latest_confirmed_missed_day': latest_missed, 'last_recorded_administration': max(taken) if taken else None,
        'notification_eligible': daily_eligible, 'eligibility_event_id': event_id,
        'policy': 'four-confirmed-daily-calendar-days-v1', 'history_complete': True,
        'historical_streaks': [{'start_date': s[0]['date'], 'end_date': s[-1]['date'], 'scheduled_days': len(s)} for s in all_streaks],
        'reporting_completeness': (sum(v for k,v in counts.items() if k != 'not_recorded')/sum(counts.values())) if sum(counts.values()) else None}
