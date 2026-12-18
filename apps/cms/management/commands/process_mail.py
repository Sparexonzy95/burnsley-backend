from datetime import timedelta
import json, urllib.request
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils.timezone import now
from apps.cms.models import MailJob
class Command(BaseCommand):
    help='Process pending transactional email jobs using a dedicated Resend API key (optional).'
    def handle(self,*args,**kwargs):
        if not settings.MAIL_ENABLED: return
        for _ in range(50):
            with transaction.atomic():
                job=MailJob.objects.select_for_update().filter(state='pending',next_attempt__lte=now()).order_by('next_attempt').first()
                if not job: return
                payload={'from':settings.MAIL_FROM,'to':job.recipients,'subject':job.subject,'text':job.body}
                if job.reply_to: payload['reply_to']=job.reply_to
                request=urllib.request.Request('https://api.resend.com/emails',data=json.dumps(payload).encode(),headers={'Authorization':'Bearer '+settings.MAIL_API_KEY,'Content-Type':'application/json','Idempotency-Key':str(job.pk)},method='POST')
                try:
                    with urllib.request.urlopen(request,timeout=15) as response:
                        if response.status not in (200,201,202): raise RuntimeError('Delivery rejected')
                    job.state='sent'
                    if job.enquiry_id:
                        from apps.cms.models import Enquiry
                        Enquiry.objects.filter(pk=job.enquiry_id).update(email_delivered=True)
                    job.body=''; job.reply_to=''
                except Exception:
                    job.attempts+=1
                    if now()-job.created_at>=timedelta(hours=24): job.state='failed'; job.body=''; job.reply_to=''
                    else: job.next_attempt=now()+timedelta(seconds=min(3600,60*2**min(job.attempts,6)))
                job.save()
