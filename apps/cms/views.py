import hashlib, hmac, json, re, uuid
from functools import wraps
from pathlib import Path
from io import BytesIO
from django.conf import settings
from django.db import transaction, IntegrityError
from django.db.models import Count
from django.db.models.functions import TruncMonth
from django.http import JsonResponse, HttpResponse
from django.core.exceptions import RequestDataTooBig
from django.utils.timezone import now
from django.core.files.storage import FileSystemStorage
from django.core.files.base import ContentFile
from PIL import Image, ImageOps
from .models import Content, Media, Enquiry, SiteSettings, MutationLock
from .validation import Check, Invalid
from apps.accounts.views import iso, audit, limited
from apps.accounts.middleware import error

Image.MAX_IMAGE_PIXELS=30_000_000

def api(methods, public=False, upload=False):
    def decorate(fn):
        @wraps(fn)
        def wrapped(request,*args,**kwargs):
            if request.method not in methods: return error(request,405,'Method not allowed.')
            if not public:
                if not request.user.is_authenticated or not request.user.is_active: return error(request,401,'Sign in required.')
                if request.user.must_change_password: return error(request,403,'Change your temporary password first.','password_change_required')
                throttle=limited(request,'admin:'+str(request.user.pk),300,60)
            else: throttle=limited(request,'public:'+request.META.get('REMOTE_ADDR',''),120,60) if request.method=='GET' else None
            if throttle: return throttle
            try:
                data={}
                if request.method in ('POST','PATCH') and not (upload and request.method=='POST'):
                    limit=16384 if request.path=='/public/enquiries' else 1048576
                    if int(request.META.get('CONTENT_LENGTH') or 0)>limit: return error(request,413,'Request too large.')
                    raw=request.body
                    if len(raw)>limit: return error(request,413,'Request too large.')
                    if raw:
                        if request.content_type!='application/json': return error(request,415,'Expected JSON.')
                        data=json.loads(raw)
                        if not isinstance(data,dict): return error(request,400,'Expected JSON object.')
                response=fn(request,data,*args,**kwargs)
                if public and request.method=='GET' and response.status_code==200: response['Cache-Control']='public, max-age=60, stale-while-revalidate=600'
                return response
            except Invalid as exc: return error(request,422,'Check the highlighted fields.',fields=exc.fields)
            except RequestDataTooBig: return error(request,413,'Request too large.')
            except (json.JSONDecodeError,UnicodeDecodeError): return error(request,400,'Invalid JSON.')
        return wrapped
    return decorate

def lock():
    MutationLock.objects.get_or_create(pk=1)
    MutationLock.objects.select_for_update().get(pk=1)

def pagination(request,items,allowed,default):
    try: page=max(1,int(request.GET.get('page',1))); size=min(100,max(1,int(request.GET.get('pageSize',20))))
    except ValueError: return error(request,400,'Invalid pagination.')
    sort=request.GET.get('sort',default); order=request.GET.get('order','desc')
    if sort not in allowed or order not in ('asc','desc'): return error(request,400,'Invalid sort.')
    items.sort(key=lambda x:(x.get(sort) is not None,x[sort] if isinstance(x.get(sort),(int,float)) else str(x.get(sort) or '').casefold(),x.get('id','')),reverse=order=='desc')
    return JsonResponse({'items':items[(page-1)*size:page*size],'total':len(items),'page':page,'pageSize':size})

def media_json(m):
    return dict(id=str(m.pk),url=settings.MEDIA_ORIGIN.rstrip('/')+'/'+m.storage_name,filename=m.filename,mimeType=m.mime_type,size=m.size,width=m.width,height=m.height,alt=m.alt,kind=m.kind,logoShape=m.logo_shape or None,createdAt=iso(m.created_at),updatedAt=iso(m.updated_at))

def expand(value):
    if isinstance(value,dict):
        if set(value)=={'mediaId'}:
            m=Media.objects.filter(pk=value['mediaId']).first()
            if m:
                obj=media_json(m); return {k:obj[k] for k in ('id','url','alt','logoShape','width','height')}
            return None
        return {k:expand(v) for k,v in value.items()}
    if isinstance(value,list): return [expand(v) for v in value]
    return value

def ref(c,v,key,required=False):
    if v is None and not required: return None
    obj=c.obj(v,key)
    try: ident=uuid.UUID(str(obj.get('id',obj.get('mediaId','')))); exists=Media.objects.filter(pk=ident,kind__in=['image','logo']).exists()
    except (ValueError,TypeError): exists=False
    if not exists: c.fail(key,'Choose an existing media asset.'); return None
    return {'mediaId':str(ident)}

def content_json(o,public=False):
    data=expand(o.data); data.update(id=str(o.pk),slug=o.slug,status=o.status,publishedAt=iso(o.published_at))
    if not public: data.update(createdAt=iso(o.created_at),updatedAt=iso(o.updated_at))
    return data

SERVICES=('vehicle-telematics','technology-procurement','technology-consulting')
SECTORS=('energy-oil-gas','engineering-construction','infrastructure','enterprise-operations')

def cta_item(c,v,key):
    v=c.obj(v,key); return {'label':c.text(v.get('label',''),key+'.label',160,1),'href':c.link(v.get('href',''),key+'.href')}

def cta_list(c,v,key):
    return [cta_item(c,x,f'{key}.{i}') for i,x in enumerate(c.arr(v,key))]

def card_items(c,v,key):
    out=[]
    for i,x in enumerate(c.arr(v,key)):
        k=f'{key}.{i}'; x=c.obj(x,k); out.append({'title':c.text(x.get('title',''),k+'.title',200,1),'description':c.text(x.get('description',''),k+'.description',2000,1)})
    return out

def validate_content(kind,d,publish=False):
    c=Check(); out={}
    out['slug']=c.text(d.get('slug',''),'slug',100,1)
    if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*',out['slug']): c.fail('slug','Use lowercase words separated by hyphens.')
    out['title']=c.text(d.get('title',''),'title',160,1)
    out['summary']=c.text(d.get('summary',''),'summary',300,1)
    seo=c.obj(d.get('seo',{}),'seo'); out['seo']={'title':c.text(seo.get('title',''),'seo.title',160),'description':c.text(seo.get('description',''),'seo.description',300),'ogImage':ref(c,seo.get('ogImage'),'seo.ogImage')}
    if kind=='insights':
        out['category']=c.text(d.get('category',''),'category',100,1)
        if out['category'] not in settings.INSIGHT_CATEGORIES: c.fail('category','Choose a configured category.')
        out['introduction']=c.text(d.get('introduction',''),'introduction',10000,int(publish))
        out['featuredImage']=ref(c,d.get('featuredImage'),'featuredImage',False)
        hf=d.get('heroFallback'); out['heroFallback']=None
        if hf is not None:
            hf=c.obj(hf,'heroFallback'); out['heroFallback']={'label':c.text(hf.get('label',''),'heroFallback.label',160,1)}
            if hf.get('description') is not None: out['heroFallback']['description']=c.text(hf['description'],'heroFallback.description',400)
        if publish and not out['featuredImage'] and not out['heroFallback']: c.fail('featuredImage','Choose a featured image or provide heroFallback.')
        out['featured']=c.boolean(d.get('featured',False),'featured')
        out['imageMode']=c.choice(d.get('imageMode','photo'),'imageMode',('photo','logo'))
        out['author']=c.text(d.get('author',''),'author',120)
        out['body']=[]
        for i,b in enumerate(c.arr(d.get('body',[]),'body',100,int(publish))):
            k=f'body.{i}'; b=c.obj(b,k); t=c.choice(b.get('type'),k+'.type',('paragraph','heading','list','quote')); block={'type':t}
            if t=='list': block['items']=[c.text(x,k+'.items.'+str(j),10000,1) for j,x in enumerate(c.arr(b.get('items',[]),k+'.items',100,1))]
            else: block['text']=c.text(b.get('text',''),k+'.text',10000,int(t=='quote'))
            if t=='heading': block['id']=c.text(b.get('id',''),k+'.id',100,1)
            if t=='quote' and 'attribution' in b: block['attribution']=c.text(b['attribution'],k+'.attribution',200)
            out['body'].append(block)
        out['relatedArticles']=[c.text(x,'relatedArticles.'+str(i),100,1) for i,x in enumerate(c.arr(d.get('relatedArticles',[]),'relatedArticles'))]
        for key in ('relatedContent','sources'): out[key]=cta_list(c,d.get(key,[]),key)
        cta=d.get('cta'); out['cta']=cta_item(c,cta,'cta') if cta is not None else None
    else:
        for k in ('clientName','industry','technologyCategory'): out[k]=c.text(d.get(k,''),k,160,int(k!='technologyCategory'))
        out['kind']=c.choice(d.get('kind','project-story'),'kind',('project-story','documentary-profile'))
        if d.get('overviewTitle') is not None: out['overviewTitle']=c.text(d['overviewTitle'],'overviewTitle',160)
        if d.get('contentType') is not None: out['contentType']=c.choice(d['contentType'],'contentType',('Project Profile','Partnership Profile'))
        if d.get('supportingHeadline') is not None: out['supportingHeadline']=c.text(d['supportingHeadline'],'supportingHeadline',300)
        out['clientLogo']=ref(c,d.get('clientLogo'),'clientLogo')
        images=c.obj(d.get('images',{}),'images'); out['images']={k:ref(c,images.get(k),'images.'+k,publish and (k=='hero' or (k=='response' and out['kind']=='project-story'))) for k in ('hero','feature','response')}
        out['details']=[]; out['sections']=[]
        for i,item in enumerate(c.arr(d.get('details',[]),'details')):
            k=f'details.{i}'; item=c.obj(item,k); out['details'].append({f:c.text(item.get(f,''),k+'.'+f,1000,1) for f in ('label','value')})
        for i,item in enumerate(c.arr(d.get('sections',[]),'sections',100,int(publish))):
            k=f'sections.{i}'; item=c.obj(item,k); sec={'id':c.text(item.get('id',''),k+'.id',100,1),'heading':c.text(item.get('heading',''),k+'.heading',200,1),'paragraphs':[c.text(x,k+'.paragraphs.'+str(j),10000,1) for j,x in enumerate(c.arr(item.get('paragraphs',[]),k+'.paragraphs',100,1))]}
            if item.get('items') is not None: sec['items']=card_items(c,item['items'],k+'.items')
            out['sections'].append(sec)
        for key,choices in [('relatedServices',SERVICES),('relatedSectors',SECTORS)]: out[key]=[c.choice(x,key+'.'+str(i),choices) for i,x in enumerate(c.arr(d.get(key,[]),key))]
        if d.get('quotes') is not None:
            out['quotes']=[{'text':c.text(c.obj(q,f'quotes.{i}').get('text',''),f'quotes.{i}.text',2000,1),'attribution':c.text(c.obj(q,f'quotes.{i}').get('attribution',''),f'quotes.{i}.attribution',200,1)} for i,q in enumerate(c.arr(d['quotes'],'quotes'))]
        for key in ('relatedContent','relatedService','relatedSolution'):
            if d.get(key) is not None: out[key]=cta_item(c,d[key],key)
        if d.get('consultation') is not None:
            con=c.obj(d['consultation'],'consultation'); out['consultation']={'heading':c.text(con.get('heading',''),'consultation.heading',160,1),'text':c.text(con.get('text',''),'consultation.text',500,1),'cta':cta_item(c,con.get('cta'),'consultation.cta')}
        for key in ('context','response'):
            if d.get(key) is not None:
                blk=c.obj(d[key],key); out[key]={'heading':c.text(blk.get('heading',''),key+'.heading',200,1),'paragraphs':[c.text(x,f'{key}.paragraphs.{i}',10000,1) for i,x in enumerate(c.arr(blk.get('paragraphs',[]),key+'.paragraphs',100,1))]}
        if d.get('challenge') is not None:
            ch=c.obj(d['challenge'],'challenge'); out['challenge']={'heading':c.text(ch.get('heading',''),'challenge.heading',200,1),'introduction':c.text(ch.get('introduction',''),'challenge.introduction',2000,1),'concerns':[c.text(x,f'challenge.concerns.{i}',1000,1) for i,x in enumerate(c.arr(ch.get('concerns',[]),'challenge.concerns',100,1))]}
        if d.get('architecture') is not None:
            ar=c.obj(d['architecture'],'architecture'); out['architecture']={'heading':c.text(ar.get('heading',''),'architecture.heading',200,1),'introduction':c.text(ar.get('introduction',''),'architecture.introduction',2000,1),'label':c.text(ar.get('label',''),'architecture.label',120,1),'stages':card_items(c,ar.get('stages',[]),'architecture.stages')}
        if d.get('technology') is not None:
            tc=c.obj(d['technology'],'technology'); groups=[]
            for i,g in enumerate(c.arr(tc.get('groups',[]),'technology.groups',100,1)):
                gk=f'technology.groups.{i}'; g=c.obj(g,gk); groups.append({'title':c.text(g.get('title',''),gk+'.title',200,1),'description':c.text(g.get('description',''),gk+'.description',2000,1),'capabilities':[c.text(x,f'{gk}.capabilities.{j}',1000,1) for j,x in enumerate(c.arr(g.get('capabilities',[]),gk+'.capabilities',100,1))]})
            out['technology']={'heading':c.text(tc.get('heading',''),'technology.heading',200,1),'groups':groups}
        if d.get('intendedValue') is not None:
            iv=c.obj(d['intendedValue'],'intendedValue'); out['intendedValue']={'heading':c.text(iv.get('heading',''),'intendedValue.heading',200,1),'introduction':c.text(iv.get('introduction',''),'intendedValue.introduction',2000,1),'objectives':[c.text(x,f'intendedValue.objectives.{i}',1000,1) for i,x in enumerate(c.arr(iv.get('objectives',[]),'intendedValue.objectives',100,1))]}
        if d.get('verifiedOutcomes') is not None:
            out['verifiedOutcomes']=[c.text(x,f'verifiedOutcomes.{i}',1000,1) for i,x in enumerate(c.arr(d['verifiedOutcomes'],'verifiedOutcomes'))]
    c.done(); return out

@api(['GET','POST'])
def contents(request,data,kind):
    if request.method=='GET': return content_list(request,kind)
    try:
        with transaction.atomic():
            lock(); cleaned=validate_content(kind,data); slug=cleaned.pop('slug'); obj=Content.objects.create(kind=kind,slug=slug,data=cleaned)
    except IntegrityError: raise Invalid({'slug':['This slug is already in use.']})
    return JsonResponse(content_json(obj),status=201)

def content_list(request,kind,public=False):
    qs=Content.objects.filter(kind=kind)
    if public: qs=qs.filter(status='published')
    items=[content_json(o,public) for o in qs]
    for key in ('status','category') if kind=='insights' else ('status','kind','industry'):
        if request.GET.get(key) and not (public and key=='status'): items=[i for i in items if i.get(key)==request.GET[key]]
    if kind=='insights' and request.GET.get('featured') in ('true','false'):
        want=request.GET['featured']=='true'; items=[i for i in items if bool(i.get('featured')) is want]
    search=request.GET.get('search','').casefold(); items=[i for i in items if not search or any(search in str(i.get(k,'')).casefold() for k in ('title','summary','clientName','category'))]
    return pagination(request,items,('publishedAt','title','category','updatedAt') if kind=='insights' else ('title','clientName','updatedAt','publishedAt'),'publishedAt' if public or kind=='insights' else 'updatedAt')

@api(['GET','PATCH','DELETE'])
def content_detail(request,data,kind,id):
    try:
        with transaction.atomic():
            lock(); obj=Content.objects.filter(kind=kind,pk=id).first()
            if not obj: return error(request,404,'Not found.')
            if request.method=='GET': return JsonResponse(content_json(obj))
            if request.method=='DELETE': audit(request,'content_deleted',id); obj.delete(); return HttpResponse(status=204)
            match=request.headers.get('If-Match')
            if match and match.strip('"')!=iso(obj.updated_at): return error(request,409,'Content changed. Reload and try again.','stale_content')
            existing={**obj.data,'slug':obj.slug}; cleaned=validate_content(kind,{**existing,**data},obj.status=='published'); obj.slug=cleaned.pop('slug'); obj.data=cleaned; obj.save()
            return JsonResponse(content_json(obj))
    except IntegrityError: raise Invalid({'slug':['This slug is already in use.']})

@api(['POST'])
def publish(request,data,kind,id,action):
    with transaction.atomic():
        lock(); obj=Content.objects.filter(kind=kind,pk=id).first()
        if not obj: return error(request,404,'Not found.')
        if action=='publish':
            validate_content(kind,{**obj.data,'slug':obj.slug},True); obj.status='published'; obj.published_at=obj.published_at or now()
        else: obj.status='draft'
        obj.save(); audit(request,'content_'+action,id); return JsonResponse(content_json(obj))

@api(['GET'],public=True)
def public_contents(request,data,kind): return content_list(request,kind,True)
@api(['GET'],public=True)
def public_detail(request,data,kind,slug):
    obj=Content.objects.filter(kind=kind,slug=slug,status='published').first()
    return JsonResponse(content_json(obj,True)) if obj else error(request,404,'Not found.')

def storage(): return FileSystemStorage(location=settings.MEDIA_ROOT)
def usages(id):
    def contains(v):
        if isinstance(v,dict): return v.get('mediaId')==str(id) or any(contains(x) for x in v.values())
        if isinstance(v,list): return any(contains(x) for x in v)
        return False
    return [{'id':str(o.pk),'kind':o.kind,'title':o.data.get('title',''),'slug':o.slug} for o in Content.objects.all() if contains(o.data)]

def media_fields(d,partial=False):
    c=Check(); out={}
    if not partial or 'alt' in d: out['alt']=c.text(d.get('alt',''),'alt',300,1)
    if not partial or 'kind' in d: out['kind']=c.choice(d.get('kind','image'),'kind',('image','logo','document'))
    if not partial or 'logoShape' in d: out['logo_shape']=c.choice(d.get('logoShape') or '','logoShape',('','wide','square','tall'))
    c.done(); return out

@api(['GET','POST'],upload=True)
def media(request,data):
    if request.method=='GET':
        items=[media_json(m) for m in Media.objects.all()]; search=request.GET.get('search','').casefold(); kind=request.GET.get('kind')
        items=[i for i in items if (not kind or i['kind']==kind) and (not search or search in (i['filename']+' '+i['alt']).casefold())]
        return pagination(request,items,('createdAt','updatedAt','filename','size'),'createdAt')
    if request.content_type!='multipart/form-data': return error(request,415,'Expected multipart upload.')
    if int(request.META.get('CONTENT_LENGTH') or 0)>11*1024*1024: return error(request,413,'File too large.')
    throttle=limited(request,'upload:'+str(request.user.pk),60,3600)
    if throttle: return throttle
    f=request.FILES.get('file')
    if not f: raise Invalid({'file':['Choose a file.']})
    if f.size>10*1024*1024: return error(request,413,'File too large.')
    fields=media_fields(request.POST); raw=f.read(); width=height=None
    # SVG is rasterized, never served as active XML. External resources are disabled by rejecting nonlocal references.
    try:
        if raw.startswith(b'%PDF-'):
            from pypdf import PdfReader
            reader=PdfReader(BytesIO(raw),strict=True)
            if reader.is_encrypted or not len(reader.pages): raise ValueError('Invalid PDF')
            mime='application/pdf'; ext='pdf'
        elif raw.lstrip().startswith((b'<svg',b'<?xml')):
            from defusedxml.ElementTree import fromstring
            import cairosvg
            root=fromstring(raw)
            if root.tag.split('}')[-1]!='svg': raise ValueError('Not SVG')
            allowed={'svg','g','path','rect','circle','ellipse','line','polyline','polygon','defs','linearGradient','radialGradient','stop','clipPath','mask','title','desc','symbol'}
            for el in root.iter():
                if el.tag.split('}')[-1] not in allowed: raise ValueError('Unsupported SVG element')
                for k,v in el.attrib.items():
                    name=k.split('}')[-1].lower()
                    if name.startswith('on') or name=='style' or (name=='href' and not v.startswith('#')) or (re.search(r'url\s*\(',v,re.I) and not re.fullmatch(r'url\(#[\w.-]+\)',v)): raise ValueError('Unsafe SVG')
            raw=cairosvg.svg2png(bytestring=raw,output_width=1200,output_height=1200,unsafe=False)
            im=Image.open(BytesIO(raw)); width,height=im.size; mime='image/png'; ext='png'
        else:
            im=Image.open(BytesIO(raw))
            if im.format not in ('JPEG','PNG','WEBP','AVIF') or im.width*im.height>30_000_000: raise ValueError('Unsupported image')
            im=ImageOps.exif_transpose(im); im.load(); width,height=im.size; buf=BytesIO(); im.convert('RGBA' if 'A' in im.getbands() else 'RGB').save(buf,format='WEBP',quality=90); raw=buf.getvalue(); mime='image/webp'; ext='webp'
    except Exception: raise Invalid({'file':['Invalid, unsupported or unsafe file.']})
    if len(raw)>10*1024*1024: return error(request,413,'Processed file too large.')
    if (fields['kind']=='document')!=(mime=='application/pdf'): raise Invalid({'kind':['Choose a kind matching the file.']})
    name=re.sub(r'[\x00-\x1f\x7f/\\]','_',f.name).lstrip('.')[:255] or 'upload'
    stored=storage().save(f'{uuid.uuid4()}.{ext}',ContentFile(raw))
    try: obj=Media.objects.create(filename=name,storage_name=stored,mime_type=mime,size=len(raw),width=width,height=height,**fields)
    except Exception: storage().delete(stored); raise
    return JsonResponse(media_json(obj),status=201)

@api(['GET','PATCH','DELETE'])
def media_detail(request,data,id):
    with transaction.atomic():
        lock(); obj=Media.objects.filter(pk=id).first()
        if not obj: return error(request,404,'Not found.')
        if request.method=='GET': return JsonResponse(media_json(obj))
        if request.method=='DELETE':
            used=usages(id)
            if used:
                response=error(request,409,'Media is still in use.','media_in_use'); payload=json.loads(response.content); payload['usages']=used; return JsonResponse(payload,status=409)
            name=obj.storage_name; obj.delete(); audit(request,'media_deleted',id); transaction.on_commit(lambda:storage().delete(name)); return HttpResponse(status=204)
        fields=media_fields(data,True)
        if 'kind' in fields and (fields['kind']=='document')!=(obj.mime_type=='application/pdf'): raise Invalid({'kind':['Choose a kind matching the file.']})
        for k,v in fields.items(): setattr(obj,k,v)
        obj.save(); return JsonResponse(media_json(obj))

@api(['GET'])
def media_usage(request,data,id):
    if not Media.objects.filter(pk=id).exists(): return error(request,404,'Not found.')
    return JsonResponse({'items':usages(id)})

DEFAULT_SETTINGS={'contact': {'primaryEmail': 'business@burnsleytechnologies.com', 'additionalEmails': ['bob@burnsleytechnologies.com', 'info@burnsley.co.uk', 'burnsley.technologies@gmail.com'], 'phones': ['+441224 964879', '+447863466508'], 'offices': [{'id': 'office-aberdeen', 'label': 'Aberdeen, Scotland', 'company': 'Burnsley Technologies Limited', 'addressLines': ['Westhill Business Park'], 'mapAddress': 'Westhill Business Park, Aberdeen, Scotland'}, {'id': 'office-port-harcourt', 'label': 'Port Harcourt, Nigeria', 'company': 'Burnsley Technologies Limited', 'addressLines': ['Burnsley Technologies Limited, Gambeta Groupe Complex, Tombia Road GRA'], 'mapAddress': 'Burnsley Technologies Limited, Gambeta Groupe Complex, Tombia Road GRA, Port Harcourt, Nigeria'}]}, 'socials': [{'label': 'Burnsley Technologies on X', 'href': 'https://x.com/BurnsleyTech', 'icon': 'icon-[bxl--twitter-x]'}, {'label': 'Burnsley Technologies on LinkedIn', 'href': 'https://www.linkedin.com/company/burnsley-technologies-ltd', 'icon': 'icon-[akar-icons--linkedin-fill]'}], 'enquiries': {'recipients': ['business@burnsleytechnologies.com']}}
def settings_row(): return SiteSettings.objects.filter(pk='settings').first() or SiteSettings(id='settings',data=DEFAULT_SETTINGS)
def settings_json(o,public=False):
    if public: return {k:o.data[k] for k in ('contact','socials')}
    return {'id':'settings',**o.data,'updatedAt':iso(o.updated_at)}

def validate_settings(d):
    c=Check(); contact=c.obj(d.get('contact'),'contact'); out={'contact':{'primaryEmail':c.email(contact.get('primaryEmail',''),'contact.primaryEmail'),'additionalEmails':[],'phones':[],'offices':[]},'socials':[],'enquiries':{'recipients':[]}}
    for i,x in enumerate(c.arr(contact.get('additionalEmails',[]),'contact.additionalEmails')): out['contact']['additionalEmails'].append(c.email(x,f'contact.additionalEmails.{i}'))
    for i,x in enumerate(c.arr(contact.get('phones',[]),'contact.phones')):
        k=f'contact.phones.{i}'; x=c.text(x,k,40,1)
        if not re.fullmatch(r'\+?[0-9][0-9 ()-]{5,}',x): c.fail(k,'Enter a valid phone number.')
        out['contact']['phones'].append(x)
    for i,x in enumerate(c.arr(contact.get('offices',[]),'contact.offices')):
        k=f'contact.offices.{i}'; x=c.obj(x,k); item={f:c.text(x.get(f,''),k+'.'+f,500,int(f in ('id','label','company'))) for f in ('id','label','company','mapAddress')}; item['addressLines']=[c.text(v,k+'.addressLines.'+str(j),300,1) for j,v in enumerate(c.arr(x.get('addressLines',[]),k+'.addressLines',20,1))]; out['contact']['offices'].append(item)
    for i,x in enumerate(c.arr(d.get('socials',[]),'socials')):
        k=f'socials.{i}'; x=c.obj(x,k); item={'label':c.text(x.get('label',''),k+'.label',120,1),'href':c.link(x.get('href',''),k+'.href',False)}
        if x.get('icon') is not None:
            icon=c.text(x['icon'],k+'.icon',100,1)
            if not re.fullmatch(r'[a-zA-Z0-9_\-\[\]]+',icon): c.fail(k+'.icon','Invalid icon identifier.')
            item['icon']=icon
        out['socials'].append(item)
    e=c.obj(d.get('enquiries'),'enquiries'); out['enquiries']['recipients']=[c.email(x,f'enquiries.recipients.{i}') for i,x in enumerate(c.arr(e.get('recipients',[]),'enquiries.recipients',5,1))]; c.done(); return out

@api(['GET','PATCH'])
def site_settings(request,data):
    with transaction.atomic():
        lock(); o=settings_row()
        if request.method=='GET': return JsonResponse(settings_json(o))
        match=request.headers.get('If-Match')
        if match and match.strip('"')!=iso(o.updated_at): return error(request,409,'Settings changed. Reload and try again.','stale_settings')
        clean=validate_settings(data); old=o.data['enquiries']['recipients']; new=clean['enquiries']['recipients']; changes=[k for k in clean if clean[k]!=o.data.get(k)]; o.data=clean; o.save(); audit(request,'settings_changed','settings',details={'fields':changes,**({'oldRecipients':old,'newRecipients':new} if old!=new else {})})
        if old!=new:
            from .mail import enqueue_alert
            from apps.accounts.models import AdminAccount
            recipients=list(set(old+new+list(AdminAccount.objects.filter(is_active=True).values_list('email',flat=True))))
            enqueue_alert(recipients,'Burnsley enquiry recipients changed',f'Previous: {", ".join(old)}\nNew: {", ".join(new)}\nChanged by: {request.user.name}')
        return JsonResponse(settings_json(o))

@api(['GET'],public=True)
def public_settings(request,data): return JsonResponse(settings_json(settings_row(),True))

def enquiry_json(o): return {'id':str(o.pk),**o.data,'status':o.status,'submittedAt':iso(o.created_at),'emailDelivered':o.email_delivered,'handledAt':iso(o.handled_at),'handledBy':o.handled_by}

@api(['POST'],public=True)
def intake(request,data):
    token=request.headers.get('Authorization',''); secret=token[7:] if token.startswith('Bearer ') else ''
    digest=hashlib.sha256(secret.encode()).hexdigest()
    if not secret or not any(hmac.compare_digest(digest,x) for x in settings.ENQUIRY_TOKEN_HASHES): return error(request,401,'Invalid website credential.')
    ip=request.headers.get('X-Forwarded-For','') if settings.TRUST_WEBSITE_IP else request.META.get('REMOTE_ADDR','')
    throttle=limited(request,'enquiry-ip:'+ip[:100],5,600) or limited(request,'enquiry-global',200,86400)
    if throttle: return throttle
    c=Check(); kind=c.choice(data.get('kind'),'kind',('contact','proposal')); clean={'kind':kind}
    for k,mn,mx in [('fullName',2,100),('company',0,120),('phone',0,40),('subject',2 if kind=='contact' else 0,120),('message',20 if kind=='contact' else 40,5000),('service',0,100),('projectTitle',3 if kind=='proposal' else 0,160),('timeline',0,120),('contactMethod',0,40)]: clean[k]=c.text(data.get(k,''),k,mx,mn)
    clean['email']=c.email(data.get('email',''),'email')
    if data.get('privacy') is not True: c.fail('privacy','Accept the privacy notice.')
    if data.get('website'): c.fail('form','Submission could not be accepted.')
    if kind=='proposal': c.choice(clean['service'],'service',('Vehicle Telematics','Technology Procurement','Technology Consulting'))
    c.done()
    with transaction.atomic():
        obj=Enquiry.objects.create(data=clean)
        from .mail import enqueue_enquiry
        enqueue_enquiry(obj,settings_row().data['enquiries']['recipients'])
    return JsonResponse({'id':str(obj.pk)},status=202)

@api(['GET'])
def enquiries(request,data):
    audit(request,'enquiries_list_viewed'); items=[enquiry_json(o) for o in Enquiry.objects.all()]; search=request.GET.get('search','').casefold()
    for key in ('status','kind'):
        if request.GET.get(key): items=[i for i in items if i[key]==request.GET[key]]
    items=[i for i in items if not search or any(search in i.get(k,'').casefold() for k in ('fullName','email','company','subject','projectTitle'))]
    return pagination(request,items,('submittedAt','status','kind'),'submittedAt')
@api(['GET','PATCH','DELETE'])
def enquiry_detail(request,data,id):
    with transaction.atomic():
        o=Enquiry.objects.select_for_update().filter(pk=id).first()
        if not o: return error(request,404,'Not found.')
        if request.method=='DELETE': audit(request,'enquiry_deleted',id); o.delete(); return HttpResponse(status=204)
        if request.method=='GET': audit(request,'enquiry_viewed',id); return JsonResponse(enquiry_json(o))
        c=Check(); status=c.choice(data.get('status'),'status',('new','handled')); c.done(); o.status=status; o.handled_at=now() if status=='handled' else None; o.handled_by=request.user.name if status=='handled' else ''; o.save(); audit(request,'enquiry_status_changed',id); return JsonResponse(enquiry_json(o))

@api(['GET'])
def stats(request,data):
    counts={k:{'total':Content.objects.filter(kind=k).count(),'draft':Content.objects.filter(kind=k,status='draft').count(),'published':Content.objects.filter(kind=k,status='published').count()} for k in ('insights','case-studies')}
    series=Content.objects.filter(kind='insights',status='published',published_at__isnull=False).annotate(month=TruncMonth('published_at')).values('month').annotate(count=Count('id')).order_by('month')
    return JsonResponse({**counts,'media':Media.objects.count(),'enquiries':{'total':Enquiry.objects.count(),'new':Enquiry.objects.filter(status='new').count()},'publishingByMonth':[{'month':r['month'].strftime('%Y-%m'),'count':r['count']} for r in series]})

def openapi_schema(request):
    if request.method!='GET': return error(request,405,'Method not allowed.')
    spec=Path(settings.BASE_DIR)/'docs'/'burnsley-openapi.json'
    return HttpResponse(spec.read_bytes(),content_type='application/json')

def swagger_docs(request):
    if request.method!='GET': return error(request,405,'Method not allowed.')
    html='<!doctype html><html><head><meta charset="utf-8"><title>Burnsley API Docs</title><link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5/swagger-ui.css"></head><body><div id="swagger-ui"></div><script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js"></script><script>SwaggerUIBundle({url:"/schema/",dom_id:"#swagger-ui"});</script></body></html>'
    return HttpResponse(html,content_type='text/html; charset=utf-8')
