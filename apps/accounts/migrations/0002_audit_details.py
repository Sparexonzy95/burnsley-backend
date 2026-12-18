from django.db import migrations, models
class Migration(migrations.Migration):
    dependencies=[('accounts','0001_initial')]
    operations=[migrations.AddField(model_name='auditevent',name='user_agent',field=models.CharField(max_length=500,blank=True)),migrations.AddField(model_name='auditevent',name='outcome',field=models.CharField(max_length=20,default='success')),migrations.AddField(model_name='auditevent',name='details',field=models.JSONField(default=dict))]
