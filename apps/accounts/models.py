import uuid
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager
from django.db import models
class AdminManager(BaseUserManager):
    def create_user(self, email, password=None, **kwargs):
        user = self.model(email=email.strip().lower(), **kwargs)
        user.set_password(password)
        user.save(using=self._db)
        return user
class AdminAccount(AbstractBaseUser):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    name = models.CharField(max_length=120)
    is_active = models.BooleanField(default=True)
    must_change_password = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    USERNAME_FIELD = 'email'
    objects = AdminManager()
class AuditEvent(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    action = models.CharField(max_length=60)
    actor = models.CharField(max_length=36, blank=True)
    target = models.CharField(max_length=64, blank=True)
    ip = models.CharField(max_length=64, blank=True)
    request_id = models.CharField(max_length=36, blank=True)
    user_agent = models.CharField(max_length=500, blank=True)
    outcome = models.CharField(max_length=20, default='success')
    details = models.JSONField(default=dict)
class RateBucket(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    count = models.PositiveIntegerField(default=0)
    until = models.FloatField(default=0)
class AdminMutationLock(models.Model):
    id = models.PositiveIntegerField(primary_key=True, default=1)
