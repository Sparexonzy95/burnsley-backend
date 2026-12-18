from django.db import migrations

DEFAULT_SETTINGS = {'contact': {'primaryEmail': 'business@burnsleytechnologies.com', 'additionalEmails': ['bob@burnsleytechnologies.com', 'info@burnsley.co.uk', 'burnsley.technologies@gmail.com'], 'phones': ['+441224 964879', '+447863466508'], 'offices': [{'id': 'office-aberdeen', 'label': 'Aberdeen, Scotland', 'company': 'Burnsley Technologies Limited', 'addressLines': ['Westhill Business Park'], 'mapAddress': 'Westhill Business Park, Aberdeen, Scotland'}, {'id': 'office-port-harcourt', 'label': 'Port Harcourt, Nigeria', 'company': 'Burnsley Technologies Limited', 'addressLines': ['Burnsley Technologies Limited, Gambeta Groupe Complex, Tombia Road GRA'], 'mapAddress': 'Burnsley Technologies Limited, Gambeta Groupe Complex, Tombia Road GRA, Port Harcourt, Nigeria'}]}, 'socials': [{'label': 'Burnsley Technologies on X', 'href': 'https://x.com/BurnsleyTech'}, {'label': 'Burnsley Technologies on LinkedIn', 'href': 'https://www.linkedin.com/company/burnsley-technologies-ltd'}], 'enquiries': {'recipients': ['business@burnsleytechnologies.com']}}

def seed(apps, schema_editor):
    apps.get_model('cms','SiteSettings').objects.get_or_create(pk='settings', defaults={'data':DEFAULT_SETTINGS})

class Migration(migrations.Migration):
    dependencies=[('cms','0001_initial')]
    operations=[migrations.RunPython(seed,migrations.RunPython.noop)]
