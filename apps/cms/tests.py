import hashlib, json, tempfile, time
from io import BytesIO
from django.test import TestCase, override_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from PIL import Image
from apps.accounts.models import AdminAccount
from .models import Content, Enquiry, Media

@override_settings(CMS_ORIGIN='http://localhost:5173',SECURE_SSL_REDIRECT=False,SESSION_COOKIE_SECURE=False,CHECK_BREACHED_PASSWORDS=False,MAIL_ENABLED=False,ENQUIRY_TOKEN_HASHES=[hashlib.sha256(b'test-webhook-token').hexdigest()])
class CMSContractTests(TestCase):
    def setUp(self):
        self.dir=tempfile.TemporaryDirectory(); self.addCleanup(self.dir.cleanup)
        self.override=override_settings(MEDIA_ROOT=self.dir.name); self.override.enable(); self.addCleanup(self.override.disable)
        self.headers={'HTTP_ORIGIN':'http://localhost:5173','HTTP_X_REQUESTED_WITH':'burnsley-cms'}
        AdminAccount.objects.create_user('test@example.com','A unique CMS passphrase!',name='Test admin',must_change_password=False)
    def login(self):
        r=self.write('post','/auth/sign-in',{'email':'test@example.com','password':'A unique CMS passphrase!'})
        self.assertEqual(r.status_code,200)
    def write(self,method,path,data=None):
        return getattr(self.client,method)(path,json.dumps(data or {}),content_type='application/json',**self.headers)
    def upload(self):
        img=BytesIO(); Image.new('RGB',(32,24),'red').save(img,'PNG')
        r=self.client.post('/media',{'file':SimpleUploadedFile('example.png',img.getvalue(),content_type='image/png'),'alt':'Sample image','kind':'image'},**self.headers)
        self.assertEqual(r.status_code,201,r.content); return r.json()
    def article(self,media=None):
        return {'slug':'a-news-item','title':'A news item','category':'Company News','summary':'A summary','introduction':'Introduction','body':[{'type':'paragraph','text':'A paragraph.'}],'featuredImage':{'id':media['id']} if media else None,'author':'','relatedArticles':[],'seo':{'title':'Title','description':'Description'},'cta':None}
    def test_protected_routes(self):
        for p in ['/insights','/case-studies','/media','/enquiries','/settings','/stats','/users']:
            self.assertEqual(self.client.get(p).status_code,401,p)
    def test_no_otp_or_signup(self):
        for p in ['/auth/otp/verify','/auth/otp/request','/auth/register','/auth/password/token']:
            self.assertEqual(self.write('post',p).status_code,404,p)
    def test_create_publish_and_unpublish(self):
        self.login(); m=self.upload(); data=self.article(m); data['status']='published'
        r=self.write('post','/insights',data); self.assertEqual(r.status_code,201,r.content); o=r.json(); self.assertEqual(o['status'],'draft'); p='/insights/'+o['id']; public='/public/insights/'+o['slug']
        self.assertEqual(self.client.get(public).status_code,404); self.assertEqual(self.write('post',p+'/publish').status_code,200)
        self.assertEqual(self.client.get(public).status_code,200); self.assertEqual(self.client.get('/public/insights').json()['total'],1)
        first=self.client.get(p).json()['publishedAt']; self.assertEqual(self.write('post',p+'/unpublish').status_code,200); self.assertEqual(self.client.get(public).status_code,404)
        self.assertEqual(self.write('post',p+'/publish').json()['publishedAt'],first)
    def test_publish_validation_and_unique_slug(self):
        self.login(); r=self.write('post','/insights',self.article()); self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(self.write('post','/insights/'+r.json()['id']+'/publish').status_code,422)
        self.assertEqual(self.write('post','/insights',self.article()).status_code,422)
    def test_mass_assignment_and_safe_link(self):
        self.login(); d=self.article(); d['cta']={'label':'Click','href':'javascript:alert(1)'}
        self.assertEqual(self.write('post','/insights',d).status_code,422)
        d['cta']=None; r=self.write('post','/insights',d); p='/insights/'+r.json()['id']; r=self.write('patch',p,{'status':'published','publishedAt':'2020-01-01','title':'Changed'})
        self.assertEqual(r.status_code,200,r.content); self.assertEqual(r.json()['status'],'draft'); self.assertIsNone(r.json()['publishedAt'])
    def test_media_reference_and_deletion(self):
        self.login(); m=self.upload(); r=self.write('post','/insights',self.article(m)); self.assertEqual(r.status_code,201,r.content); path='/media/'+m['id']
        self.assertEqual(self.write('patch',path,{'alt':'Updated alt'}).status_code,200)
        self.assertEqual(self.client.get('/insights/'+r.json()['id']).json()['featuredImage']['alt'],'Updated alt')
        self.assertEqual(self.client.get(path+'/usage').json()['items'][0]['id'],r.json()['id'])
        self.assertEqual(self.client.delete(path,**self.headers).status_code,409)
    def test_bad_file(self):
        self.login(); r=self.client.post('/media',{'file':SimpleUploadedFile('bad.png',b'invalid'),'alt':'bad'},**self.headers); self.assertEqual(r.status_code,422)
    def test_invalid_case_service(self):
        self.login(); d={'slug':'project','title':'Project','summary':'Summary','clientName':'Client','industry':'Industry','relatedServices':['not-real']}; r=self.write('post','/case-studies',d); self.assertEqual(r.status_code,422); self.assertIn('relatedServices.0',r.json()['fieldErrors'])
    def test_settings_public_projection_and_conflict(self):
        self.assertNotIn('enquiries',self.client.get('/public/settings').json()); self.login(); d=self.client.get('/settings').json()
        r=self.client.patch('/settings',json.dumps(d),content_type='application/json',HTTP_IF_MATCH='"stale"',**self.headers); self.assertEqual(r.status_code,409)
    def test_webhook_and_admin_handling(self):
        d={'kind':'contact','fullName':'Example Client','email':'client@example.com','subject':'Enquiry','message':'This is a sufficiently long enquiry message.','privacy':True}
        self.assertEqual(self.client.post('/public/enquiries',json.dumps(d),content_type='application/json').status_code,401)
        r=self.client.post('/public/enquiries',json.dumps(d),content_type='application/json',HTTP_AUTHORIZATION='Bearer test-webhook-token'); self.assertEqual(r.status_code,202,r.content)
        ident=r.json()['id']; self.assertEqual(Enquiry.objects.count(),1); self.login(); r=self.write('patch','/enquiries/'+ident,{'status':'handled','fullName':'Forbidden overwrite'}); self.assertEqual(r.status_code,200); self.assertEqual(r.json()['fullName'],'Example Client'); self.assertEqual(r.json()['handledBy'],'Test admin')
    def test_webhook_revalidation(self):
        r=self.client.post('/public/enquiries',json.dumps({'kind':'contact','privacy':False}),content_type='application/json',HTTP_AUTHORIZATION='Bearer test-webhook-token'); self.assertEqual(r.status_code,422)
    def test_bad_sort(self):
        self.login(); self.assertEqual(self.client.get('/insights?sort=password').status_code,400)
    def test_seed_import_is_idempotent(self):
        call_command('import_website_content'); self.assertEqual(Content.objects.count(),13); self.assertEqual(Media.objects.count(),17); self.assertEqual(Content.objects.filter(status='published').count(),0); call_command('import_website_content'); self.assertEqual(Content.objects.count(),13)
    def test_frontend_sync_insights_and_concurrency(self):
        self.login()
        d=self.article(); d['slug']='call-bob'; d['heroFallback']={'label':'Call Bob Nigeria'}; d['featured']=True
        r=self.write('post','/insights',d); self.assertEqual(r.status_code,201,r.content); ident=r.json()['id']
        self.assertEqual(self.write('post',f'/insights/{ident}/publish').status_code,200)
        self.assertEqual(self.client.get('/public/insights?featured=true').json()['total'],1)
        self.assertEqual(self.client.get('/public/insights?featured=false').json()['total'],0)
        r=self.client.patch(f'/insights/{ident}',json.dumps({'title':'Updated'}),content_type='application/json',HTTP_IF_MATCH='"stale"',**self.headers)
        self.assertEqual(r.status_code,409)
    def test_media_expand_includes_logo_shape_and_dimensions(self):
        self.login(); m=self.upload(); r=self.write('post','/insights',self.article(m)); self.assertEqual(r.status_code,201)
        fi=r.json()['featuredImage']; self.assertEqual(fi['width'],32); self.assertEqual(fi['height'],24); self.assertIn('logoShape',fi)
    def test_case_study_frontend_fields_and_social_icons(self):
        self.login()
        d={'slug':'catamaran','title':'Catamaran','overviewTitle':'Catamaran Overview','contentType':'Project Profile','supportingHeadline':'Supporting','summary':'Summary','clientName':'Catamaran','industry':'Marine','kind':'documentary-profile','sections':[{'id':'overview','heading':'Overview','paragraphs':['Body'],'items':[{'title':'Scope','description':'Details'}]}],'quotes':[{'text':'Great work','attribution':'Director'}],'consultation':{'heading':'Talk','text':'Reach out','cta':{'label':'Contact','href':'/contact'}},'relatedContent':{'label':'Insight','href':'/insights/a'}}
        r=self.write('post','/case-studies',d); self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(r.json()['quotes'][0]['attribution'],'Director')
        self.assertEqual(r.json()['sections'][0]['items'][0]['title'],'Scope')
        s=self.client.get('/public/settings').json(); self.assertIn('icon',s['socials'][0])
    def test_schema_and_docs_endpoints(self):
        r=self.client.get('/schema/'); self.assertEqual(r.status_code,200); self.assertEqual(r.json()['openapi'],'3.0.3')
        self.assertEqual(self.client.get('/docs/').status_code,200)
