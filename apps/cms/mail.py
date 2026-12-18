from django.conf import settings
from django.utils.timezone import now
from .models import MailJob

def enqueue_alert(recipients,subject,body):
    if settings.MAIL_ENABLED: MailJob.objects.create(recipients=recipients,subject=subject,body=body,next_attempt=now())

def enqueue_enquiry(obj,recipients):
    if not settings.MAIL_ENABLED: return
    d=obj.data
    title=(d['subject'] or d['projectTitle']).replace('\r',' ').replace('\n',' ')[:80]
    MailJob.objects.create(enquiry=obj,recipients=recipients,subject='New website enquiry: '+title,body='\n'.join(f'{k}: {v}' for k,v in d.items())+'\n\n'+settings.CMS_ORIGIN+'/dashboard/enquiries?open='+str(obj.pk),reply_to=d['email'],next_attempt=now())
