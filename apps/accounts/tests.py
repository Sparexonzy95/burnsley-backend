import json,time
from django.test import TestCase, Client, override_settings
from apps.accounts.models import AdminAccount
@override_settings(CMS_ORIGIN='http://localhost:5173',SECURE_SSL_REDIRECT=False,SESSION_COOKIE_SECURE=False,CHECK_BREACHED_PASSWORDS=False)
class AuthTests(TestCase):
    def setUp(self):
        self.admin=AdminAccount.objects.create_user('owner@example.com','A long independent passphrase!',name='Owner',must_change_password=False)
        self.headers={'HTTP_ORIGIN':'http://localhost:5173','HTTP_X_REQUESTED_WITH':'burnsley-cms'}
    def post(self,path,data,client=None): return (client or self.client).post(path,json.dumps(data),content_type='application/json',**self.headers)
    def login(self,client=None,email='owner@example.com',password='A long independent passphrase!'): return self.post('/auth/sign-in',{'email':email,'password':password},client)
    def test_sign_in(self):
        self.assertEqual(self.client.get('/auth/session').status_code,401); self.assertEqual(self.login().status_code,200); self.assertEqual(self.client.get('/auth/session').json()['user']['role'],'admin')
    def test_csrf(self): self.assertEqual(self.client.post('/auth/sign-in',{},content_type='application/json').status_code,403)
    def test_wrong_password(self): self.assertEqual(self.login(password='wrong').status_code,401)
    def test_change_revokes_other_session(self):
        other=Client(); self.login(other); self.login(); r=self.post('/auth/password/change',{'currentPassword':'A long independent passphrase!','newPassword':'A different long passphrase!'}); self.assertEqual(r.status_code,204); self.assertEqual(other.get('/auth/session').status_code,401); self.assertEqual(self.client.get('/auth/session').status_code,200)
    def test_create_and_force_change(self):
        self.login(); r=self.post('/users',{'name':'Second','email':'second@example.com'}); self.assertEqual(r.status_code,201); other=Client(); self.login(other,'second@example.com',r.json()['temporaryPassword']); self.assertEqual(other.get('/users').status_code,403); self.assertTrue(other.get('/auth/session').json()['mustChangePassword'])
    def test_self_removal(self):
        self.login(); self.assertEqual(self.client.delete('/users/'+str(self.admin.pk),**self.headers).status_code,409)
    def test_idle(self):
        self.login(); s=self.client.session; s['seen']=time.time()-1801; s.save(); r=self.client.get('/auth/session'); self.assertEqual(r.status_code,401); self.assertEqual(r.json()['code'],'session_expired')
    def test_logout(self):
        self.login(); self.assertEqual(self.post('/auth/sign-out',{}).status_code,204); self.assertEqual(self.client.get('/auth/session').status_code,401)
