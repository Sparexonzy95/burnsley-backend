from datetime import timedelta
from django.core.management.base import BaseCommand
from django.core.management import call_command
from django.utils.timezone import now
from apps.cms.models import Enquiry, MailJob
from apps.accounts.models import AuditEvent, RateBucket
import time
class Command(BaseCommand):
    help='Remove expired enquiry data, audit records and rate counters.'
    def handle(self,*args,**kwargs):
        t=now()
        def months_ago(n):
            import calendar
            month=t.month-1-n; year=t.year+month//12; month=month%12+1
            return t.replace(year=year,month=month,day=min(t.day,calendar.monthrange(year,month)[1]))
        Enquiry.objects.filter(created_at__lte=months_ago(24)).delete()
        MailJob.objects.filter(created_at__lte=t-timedelta(days=30)).delete()
        AuditEvent.objects.filter(created_at__lte=months_ago(12)).delete()
        RateBucket.objects.filter(until__lt=time.time()-86400).delete()
        call_command('clearsessions')
