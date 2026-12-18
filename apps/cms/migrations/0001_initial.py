import uuid
import django.db.models.deletion
from django.db import migrations, models

def record():
    return [('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),('created_at',models.DateTimeField(auto_now_add=True)),('updated_at',models.DateTimeField(auto_now=True))]
class Migration(migrations.Migration):
    initial=True
    dependencies=[]
    operations=[
        migrations.CreateModel(name='Content',fields=record()+[('kind',models.CharField(max_length=20)),('slug',models.SlugField(max_length=100)),('status',models.CharField(max_length=12,default='draft')),('published_at',models.DateTimeField(null=True)),('data',models.JSONField(default=dict))],options={'constraints':[models.UniqueConstraint(fields=['kind','slug'],name='unique_content_slug')]}),
        migrations.CreateModel(name='Media',fields=record()+[('filename',models.CharField(max_length=255)),('storage_name',models.CharField(max_length=100,unique=True)),('mime_type',models.CharField(max_length=100)),('size',models.PositiveBigIntegerField()),('width',models.PositiveIntegerField(null=True)),('height',models.PositiveIntegerField(null=True)),('alt',models.CharField(max_length=300)),('kind',models.CharField(max_length=12)),('logo_shape',models.CharField(max_length=40,blank=True))]),
        migrations.CreateModel(name='Enquiry',fields=record()+[('data',models.JSONField(default=dict)),('status',models.CharField(max_length=12,default='new')),('handled_at',models.DateTimeField(null=True)),('handled_by',models.CharField(max_length=120,blank=True)),('email_delivered',models.BooleanField(default=False))]),
        migrations.CreateModel(name='SiteSettings',fields=[('id',models.CharField(primary_key=True,max_length=20,default='settings',serialize=False)),('data',models.JSONField(default=dict)),('updated_at',models.DateTimeField(auto_now=True))]),
        migrations.CreateModel(name='MutationLock',fields=[('id',models.PositiveIntegerField(primary_key=True,default=1,serialize=False))]),
        migrations.CreateModel(name='MailJob',fields=record()+[('recipients',models.JSONField(default=list)),('subject',models.CharField(max_length=200)),('body',models.TextField()),('reply_to',models.EmailField(max_length=254,blank=True)),('attempts',models.PositiveIntegerField(default=0)),('next_attempt',models.DateTimeField()),('state',models.CharField(max_length=12,default='pending')),('enquiry',models.ForeignKey(null=True,on_delete=django.db.models.deletion.CASCADE,to='cms.enquiry'))]),
    ]
