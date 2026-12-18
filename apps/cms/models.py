import uuid
from django.db import models

class Record(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        abstract = True

class Content(Record):
    kind = models.CharField(max_length=20)
    slug = models.SlugField(max_length=100)
    status = models.CharField(max_length=12, default='draft')
    published_at = models.DateTimeField(null=True)
    data = models.JSONField(default=dict)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['kind','slug'], name='unique_content_slug')]

class Media(Record):
    filename = models.CharField(max_length=255)
    storage_name = models.CharField(max_length=100, unique=True)
    mime_type = models.CharField(max_length=100)
    size = models.PositiveBigIntegerField()
    width = models.PositiveIntegerField(null=True)
    height = models.PositiveIntegerField(null=True)
    alt = models.CharField(max_length=300)
    kind = models.CharField(max_length=12)
    logo_shape = models.CharField(max_length=40, blank=True)

class Enquiry(Record):
    data = models.JSONField(default=dict)
    status = models.CharField(max_length=12, default='new')
    handled_at = models.DateTimeField(null=True)
    handled_by = models.CharField(max_length=120, blank=True)
    email_delivered = models.BooleanField(default=False)

class SiteSettings(models.Model):
    id = models.CharField(primary_key=True, max_length=20, default='settings')
    data = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)

class MutationLock(models.Model):
    id = models.PositiveIntegerField(primary_key=True, default=1)

class MailJob(Record):
    enquiry = models.ForeignKey(Enquiry,null=True,on_delete=models.CASCADE)
    recipients = models.JSONField(default=list)
    subject = models.CharField(max_length=200)
    body = models.TextField()
    reply_to = models.EmailField(blank=True)
    attempts = models.PositiveIntegerField(default=0)
    next_attempt = models.DateTimeField()
    state = models.CharField(max_length=12,default='pending')
