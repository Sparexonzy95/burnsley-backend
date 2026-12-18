from getpass import getpass
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from apps.accounts.models import AdminAccount, AuditEvent
from apps.accounts.views import valid_password, lock_admin_mutations, PasswordCheckUnavailable
class Command(BaseCommand):
    help='Emergency recovery by an authorized server operator; no email involved.'
    def add_arguments(self,parser): parser.add_argument('--email',required=True)
    def handle(self,*args,**options):
        email=options['email'].strip().lower(); password=getpass('Temporary CMS password: ')
        if password!=getpass('Confirm temporary CMS password: '): raise CommandError('Passwords do not match.')
        try: reason=valid_password(password,email)
        except PasswordCheckUnavailable as exc: raise CommandError(str(exc))
        if reason: raise CommandError(reason)
        with transaction.atomic():
            lock_admin_mutations(); user=AdminAccount.objects.filter(email=email,is_active=True).first()
            if not user: raise CommandError('Administrator not found.')
            user.set_password(password); user.must_change_password=True; user.save(update_fields=['password','must_change_password']); AuditEvent.objects.create(action='emergency_reset',target=str(user.pk))
        self.stdout.write(self.style.SUCCESS('Password reset. Previous sessions are invalidated.'))
