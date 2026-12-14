"""Durable routine delivery with fenced claims. No emergency pipeline calls."""
from datetime import timedelta
import uuid
from . import health_alert_store as store, health_alert_evaluator as evaluator
from .config import settings

class SMTPTransport:
    """Reuses existing SMTP configuration. SMTP has no exactly-once guarantee."""
    def send(self,destination,key):
        import smtplib
        from email.message import EmailMessage
        message=EmailMessage()
        message['From']=settings.smtp_from_email;message['To']=destination
        message['Subject']='LIFORA notification'
        message['Message-ID']='<'+key+'@lifora.local>'
        message.set_content('A routine notification is available. Sign in to LIFORA to review it.')
        connection=None;started=False
        try:
            connection=smtplib.SMTP(settings.smtp_host,settings.smtp_port,timeout=20)
            if settings.smtp_use_tls:connection.starttls()
            if settings.smtp_username:connection.login(settings.smtp_username,settings.smtp_password)
            started=True
            refused=connection.send_message(message)
            return 'permanent' if refused else 'accepted'
        except smtplib.SMTPRecipientsRefused:return 'permanent'
        except smtplib.SMTPAuthenticationError:return 'permanent'
        except Exception:return 'unknown' if started else 'retry'
        finally:
            if connection:
                try:connection.close()
                except Exception:pass

def finish(ident,token,state,reason,next_at=None):
    def operation(row):
        if row.get('lease_token')!=token or row['status']!='processing':return False
        row.update(status=state,reason=reason,next_attempt_at=next_at,lease_until=None,phase=None)
        store.audit(row,'delivery_'+state,reason)
    return store.change(store.db.routine_notification_jobs,ident,operation)

def process_job(ident,transport=None):
    now=store.now();token=uuid.uuid4().hex
    def claim(row):
        if row['status']=='processing':
            if store.aware(row['lease_until'])>now:return False
            if row['channel']!='in_app' and row.get('phase')=='sending':
                row.update(status='unknown',reason='interrupted_after_send_boundary',lease_until=None)
                store.audit(row,'delivery_unknown',row['reason']);return
            row.update(status='pending',phase=None)
        if row['status'] not in {'pending','failed','suppressed'}:return False
        if row.get('reason')=='overlapping_corrected_streak':return False
        if row.get('next_attempt_at') and store.aware(row['next_attempt_at'])>now:return False
        row.update(status='processing',lease_token=token,lease_until=now+timedelta(seconds=settings.routine_alert_lease_seconds),phase='prepared')
        store.audit(row,'delivery_claimed','worker_claim')
    job=store.change(store.db.routine_notification_jobs,ident,claim)
    if job['status']!='processing' or job.get('lease_token')!=token:return job
    try:
        event=evaluator.reconcile(job['alert_id'])
        if event['evaluation_state']!='complete':
            return finish(ident,token,'failed','source_evaluation_failed',now+timedelta(seconds=60))
        if event['status']!='open':return finish(ident,token,'cancelled','source_no_longer_applicable')
        prior=evaluator.previous_delivery(event,job['username'],job['channel'])
        if prior:
            if prior['status']=='processing':
                return finish(ident,token,'suppressed','related_delivery_in_progress',now+timedelta(minutes=5))
            return finish(ident,token,'suppressed','overlapping_corrected_streak')
        user=store.db.users.find_one({'username':job['username']})
        if not store.recipient(user,event):return finish(ident,token,'cancelled','recipient_not_authorized')
        prefs=evaluator.preferences(user['username'])
        if not prefs[job['channel']]:return finish(ident,token,'suppressed','preference_disabled',now+timedelta(minutes=5))
        destination=None
        if job['channel']=='email':
            if not settings.routine_external_enabled:
                return finish(ident,token,'suppressed','external_disabled',now+timedelta(minutes=5))
            if not (user.get('email') and user.get('email_verified') is True and user.get('email_verified_address')==user.get('email')):
                return finish(ident,token,'suppressed','destination_not_verified',now+timedelta(minutes=5))
            if transport is None and not (settings.smtp_host and settings.smtp_from_email):
                return finish(ident,token,'suppressed','provider_unconfigured',now+timedelta(minutes=5))
            destination=user['email']
        if job['attempts']>=settings.routine_alert_max_attempts:return finish(ident,token,'cancelled','retry_limit')
        # Persist the ambiguous-send boundary before any external call.
        def begin(row):
            if row.get('lease_token')!=token or row['status']!='processing' or store.aware(row['lease_until'])<=store.now():return False
            row['phase']='sending';row['attempts']+=1;store.audit(row,'delivery_attempt','send_boundary')
        sending=store.change(store.db.routine_notification_jobs,ident,begin)
        if sending.get('lease_token')!=token or sending.get('phase')!='sending' or sending['status']!='processing':return sending
        if job['channel']=='in_app':
            store.receipt(event,user)
            outcome='accepted'
        else:
            try:outcome=(transport or SMTPTransport()).send(destination,job['job_id'])
            except Exception:outcome='unknown'
        if outcome=='accepted':return finish(ident,token,'delivered','in_app_available' if job['channel']=='in_app' else 'provider_accepted_not_carrier_confirmed')
        if outcome=='retry' and sending['attempts']<settings.routine_alert_max_attempts:
            delay=min(3600,30*(2**(sending['attempts']-1)))
            return finish(ident,token,'failed','temporary_failure',now+timedelta(seconds=delay))
        if outcome=='permanent' or outcome=='retry':return finish(ident,token,'cancelled','permanent_failure' if outcome=='permanent' else 'retry_limit')
        return finish(ident,token,'unknown','provider_acknowledgement_ambiguous')
    except Exception:
        # We did not cross an untracked network boundary; existing lease recovery
        # distinguishes prepared from sending without leaking exception bodies.
        persisted=store.db.routine_notification_jobs.find_one({'_id':ident})
        if persisted and persisted.get('phase')=='sending' and persisted['channel']!='in_app':
            return finish(ident,token,'unknown','interrupted_after_send_boundary')
        return finish(ident,token,'failed','evaluation_unavailable',now+timedelta(seconds=60))

def deliver_once(batch=None,transport=None):
    return evaluator.scan('deliveries',store.db.routine_notification_jobs,
        {'status':{'$in':['pending','failed','suppressed','processing']}},batch or settings.routine_alert_batch_size,
        lambda row:process_job(row['_id'],transport))
