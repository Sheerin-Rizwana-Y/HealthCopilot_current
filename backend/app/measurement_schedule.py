"""UTC calendar periods; no synthetic measurements or notification delivery."""
import calendar
import hashlib
from datetime import datetime,timedelta,timezone
UTC=timezone.utc

def stamp(value):
    return datetime.fromisoformat(value.replace('Z','+00:00')).astimezone(UTC) if isinstance(value,str) else value.astimezone(UTC)

def anchor(snapshot):
    return datetime.fromisoformat(snapshot['configuration']['effective_date']).replace(tzinfo=UTC)

def interval(snapshot):
    f=snapshot['configuration']['frequency'];kind=f['kind']
    if kind=='as_needed':return None
    if kind=='custom':return f['interval_unit'],f['interval']
    return {'daily':('days',1),'weekly':('days',7),'biweekly':('days',14),'monthly':('months',1),'quarterly':('months',3)}[kind]

def boundary(snapshot,index):
    base=anchor(snapshot);unit,n=interval(snapshot)
    if unit=='months':
        total=base.year*12+base.month-1+index*n
        year,month=divmod(total,12);month+=1
        if not 1<=year<=9999:raise ValueError('Calendar boundary outside supported years')
        return base.replace(year=year,month=month,day=min(base.day,calendar.monthrange(year,month)[1]))
    return base+timedelta(**{unit:index*n})

def period_index(snapshot,at):
    base=anchor(snapshot);unit,n=interval(snapshot)
    if unit=='months':
        index=((at.year-base.year)*12+at.month-base.month)//n
        if boundary(snapshot,index)>at:index-=1
        return index
    return int((at-base)//timedelta(**{unit:n}))

def segments(row):
    result=[]
    for event in row['history']:
        snap=event['snapshot']
        # A later doctor action supersedes versions still pending activation.
        while len(result)>1 and result[-1]['start']>stamp(event['recorded_at']):
            result.pop()
            result[-1]['end']=None
        start=anchor(snap) if not result else max(anchor(snap),stamp(event['recorded_at']),result[-1]['start'])
        # Active changes begin at the next old-frequency boundary. The old
        # period, including any completion, is never split by a routine edit.
        if result and snap['status']=='active' and result[-1]['snapshot']['status']=='active':
            previous=result[-1]['snapshot']
            if interval(previous):
                i=period_index(previous,start)
                b=boundary(previous,i)
                start=b if b==start else boundary(previous,i+1)
        if result and snap['status']=='inactive':
            start=max(stamp(event['recorded_at']),result[-1]['start'])
        if result:result[-1]['end']=start
        result.append({'snapshot':snap,'start':start,'end':None})
    return result

def applicable(row,at):
    return next((s for s in reversed(segments(row)) if s['start']<=at and (s['end'] is None or at<s['end'])),None)

def period(segment,at):
    snap=segment['snapshot']
    if not interval(snap):return None
    index=period_index(snap,at)
    start=max(boundary(snap,index),segment['start'])
    end=boundary(snap,index+1)
    identity=hashlib.sha256(f"{snap['configuration_id']}:{snap['version']}:{start.isoformat()}".encode()).hexdigest()
    return {'period_id':identity,'configuration_id':snap['configuration_id'],'configuration_version':snap['version'],
        'start':start,'end':end,'timezone':'UTC'}
