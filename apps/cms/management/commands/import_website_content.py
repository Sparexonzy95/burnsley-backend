import hashlib,json
from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from django.core.files.base import ContentFile
from apps.cms.models import Content,Media
from apps.cms.views import storage,validate_content,lock
from apps.cms.validation import Invalid
class Command(BaseCommand):
    help='Import the bundled original website data as drafts. Existing slugs are never overwritten.'
    def handle(self,*args,**kwargs):
        root=settings.BASE_DIR/'seed'; manifest=json.loads((root/'manifest.json').read_text()); created=[]; counts={}
        try:
            with transaction.atomic():
                lock()
                for m in manifest['media']:
                    path=root/'images'/m['file']; raw=path.read_bytes()
                    if hashlib.sha256(raw).hexdigest()!=m['sha256']: raise CommandError('Seed asset checksum mismatch.')
                    existing=Media.objects.filter(pk=m['id']).first()
                    if existing:
                        if existing.storage_name!=m['file']: raise CommandError('Seed media identifier collision.')
                        continue
                    store=storage(); name=m['file']
                    if store.exists(name):
                        with store.open(name) as f:
                            if hashlib.sha256(f.read()).hexdigest()!=m['sha256']: raise CommandError('Seed asset collision.')
                    else:
                        saved=store.save(name,ContentFile(raw)); created.append(saved)
                        if saved!=name: raise CommandError('Seed asset collision.')
                    Media.objects.create(id=m['id'],filename=m['filename'],storage_name=name,mime_type=m['mimeType'],size=m['size'],width=m['width'],height=m['height'],alt=m['alt'],kind=m['kind'],logo_shape=m['logoShape'])
                for kind in ('insights','case-studies'):
                    counts[kind]=0
                    for entry in manifest[kind]:
                        if Content.objects.filter(kind=kind,slug=entry['slug']).exists(): continue
                        try: data=validate_content(kind,entry)
                        except Invalid as exc: raise CommandError(f"{entry['slug']}: {exc.fields}")
                        slug=data.pop('slug'); Content.objects.create(kind=kind,slug=slug,data=data); counts[kind]+=1
        except Exception:
            for name in created: storage().delete(name)
            raise
        self.stdout.write(self.style.SUCCESS(f'Imported drafts: {counts}. Review seed/manifest.json before publishing.'))
