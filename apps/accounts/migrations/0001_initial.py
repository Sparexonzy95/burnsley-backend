import uuid
from django.db import migrations, models
class Migration(migrations.Migration):
    initial=True
    dependencies=[]
    operations=[
        migrations.CreateModel(name='AdminAccount',fields=[('password',models.CharField(max_length=128,verbose_name='password')),('last_login',models.DateTimeField(blank=True,null=True,verbose_name='last login')),('id',models.UUIDField(default=uuid.uuid4,editable=False,primary_key=True,serialize=False)),('email',models.EmailField(max_length=254,unique=True)),('name',models.CharField(max_length=120)),('is_active',models.BooleanField(default=True)),('must_change_password',models.BooleanField(default=True)),('created_at',models.DateTimeField(auto_now_add=True))]),
        migrations.CreateModel(name='AuditEvent',fields=[('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),('created_at',models.DateTimeField(auto_now_add=True)),('action',models.CharField(max_length=60)),('actor',models.CharField(blank=True,max_length=36)),('target',models.CharField(blank=True,max_length=64)),('ip',models.CharField(blank=True,max_length=64)),('request_id',models.CharField(blank=True,max_length=36))]),
        migrations.CreateModel(name='RateBucket',fields=[('key',models.CharField(max_length=64,primary_key=True,serialize=False)),('count',models.PositiveIntegerField(default=0)),('until',models.FloatField(default=0))]),
        migrations.CreateModel(name='AdminMutationLock',fields=[('id',models.PositiveIntegerField(default=1,primary_key=True,serialize=False))]),
    ]
