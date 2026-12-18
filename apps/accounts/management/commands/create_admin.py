from getpass import getpass
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.db import transaction
from apps.accounts.models import AdminAccount, AuditEvent
from apps.accounts.views import valid_password, lock_admin_mutations, PasswordCheckUnavailable
class Command(BaseCommand):
    help='Bootstrap the first administrator using an independent CMS password.'
    def add_arguments(self,parser):
        parser.add_argument('--email',required=True); parser.add_argument('--name',required=True)
    def handle(self,*args,**options):
        email=options['email'].strip().lower(); name=options['name'].strip()
        try: validate_email(email)
        except ValidationError: raise CommandError('Invalid email.')
        if not name or len(name)>120: raise CommandError('Invalid name.')
        password=getpass('New CMS password: ')
        if password!=getpass('Confirm CMS password: '): raise CommandError('Passwords do not match.')
        try: reason=valid_password(password,email)
        except PasswordCheckUnavailable as exc: raise CommandError(str(exc))
        if reason: raise CommandError(reason)
        with transaction.atomic():
            lock_admin_mutations()
            if AdminAccount.objects.exists(): raise CommandError('Bootstrap is only for the first administrator.')
            user=AdminAccount.objects.create_user(email,password,name=name,must_change_password=False)
            AuditEvent.objects.create(action='bootstrap_admin',target=str(user.pk))
        self.stdout.write(self.style.SUCCESS('Administrator created.'))
