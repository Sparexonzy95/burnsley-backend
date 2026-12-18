from django.db import migrations

ICONS = {
    'https://x.com/BurnsleyTech': 'icon-[bxl--twitter-x]',
    'https://www.linkedin.com/company/burnsley-technologies-ltd': 'icon-[akar-icons--linkedin-fill]',
}

def add_icons(apps, schema_editor):
    SiteSettings = apps.get_model('cms', 'SiteSettings')
    obj = SiteSettings.objects.filter(pk='settings').first()
    if not obj:
        return
    socials = obj.data.get('socials', [])
    changed = False
    for item in socials:
        if isinstance(item, dict) and not item.get('icon') and item.get('href') in ICONS:
            item['icon'] = ICONS[item['href']]
            changed = True
    if changed:
        obj.save(update_fields=['data'])

class Migration(migrations.Migration):
    dependencies = [('cms', '0002_seed_settings')]
    operations = [migrations.RunPython(add_icons, migrations.RunPython.noop)]
