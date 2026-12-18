import hashlib, json, secrets, time
from datetime import datetime, timezone
from functools import wraps
from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.hashers import make_password
from django.core.exceptions import ValidationError, RequestDataTooBig
from django.core.validators import validate_email
from django.db import transaction, IntegrityError, connection
from django.http import JsonResponse, HttpResponse
from django.utils.timezone import now
from .models import AdminAccount, AuditEvent, RateBucket, AdminMutationLock
from .middleware import error

def iso(value): return value.isoformat(timespec='milliseconds').replace('+00:00','Z') if value else None
def person(user): return {'id':str(user.pk),'name':user.name,'email':user.email,'role':'admin','status':'active','lastSignInAt':iso(user.last_login),'createdAt':iso(user.created_at)}
def session(request): return {'user':{k:v for k,v in person(request.user).items() if k in ('id','name','email','role')},'expiresAt':iso(datetime.fromtimestamp(request.session['started']+settings.ABSOLUTE_TIMEOUT,timezone.utc)),'idleTimeoutSeconds':settings.IDLE_TIMEOUT,'mustChangePassword':request.user.must_change_password}
def audit(request,action,target='',details=None,outcome='success'):
    AuditEvent.objects.create(action=action,actor=str(request.user.pk or '') if request.user.is_authenticated else '',target=str(target),ip=request.META.get('REMOTE_ADDR','')[:64],request_id=request.request_id,user_agent=request.headers.get('User-Agent','')[:500],details=details or {},outcome=outcome)
def bucket(key,limit,period,increment=True):
    key=hashlib.sha256(key.encode()).hexdigest(); t=time.time()
    with transaction.atomic():
        row,_=RateBucket.objects.get_or_create(key=key,defaults={'until':t+period})
        row=RateBucket.objects.select_for_update().get(pk=key)
        if row.until<=t: row.count=0; row.until=t+period
        if row.count>=limit: return max(1,int(row.until-t)+1)
        if increment: row.count+=1
        row.save(); return 0

def limited(request,key,limit,period):
    wait=bucket(key,limit,period)
    if wait:
        r=error(request,429,'Too many requests. Try again later.','rate_limited'); r['Retry-After']=str(wait); return r

def endpoint(methods,protected=True,allow_temporary=False):
    def deco(fn):
        @wraps(fn)
        def wrapped(request,*args,**kwargs):
            if request.method not in methods: return error(request,405,'Method not allowed.')
            if protected:
                if not request.user.is_authenticated or not request.user.is_active: return error(request,401,'Sign in required.')
                if request.user.must_change_password and not allow_temporary: return error(request,403,'Change your temporary password first.','password_change_required')
                throttle=limited(request,'admin:'+str(request.user.pk),300,60)
                if throttle: return throttle
            data={}
            if request.method=='POST':
                try: raw=request.body
                except RequestDataTooBig: return error(request,413,'Request too large.')
                if not raw: return fn(request,data,*args,**kwargs)
                if request.content_type!='application/json': return error(request,415,'Expected JSON.')
                try: data=json.loads(raw)
                except (ValueError,UnicodeError): return error(request,400,'Invalid JSON.')
                if not isinstance(data,dict): return error(request,400,'Expected object.')
            return fn(request,data,*args,**kwargs)
        return wrapped
    return deco

class PasswordCheckUnavailable(Exception): pass

def valid_password(password,email):
    if not isinstance(password,str) or not 12<=len(password)<=128: return 'Use 12–128 characters.'
    if email.lower() in password.lower() or (len(email.split('@')[0])>=4 and email.split('@')[0].lower() in password.lower()): return 'Do not include your email address or email username.'
    if settings.CHECK_BREACHED_PASSWORDS:
        import urllib.request
        digest=hashlib.sha1(password.encode('utf-8')).hexdigest().upper()
        try:
            req=urllib.request.Request('https://api.pwnedpasswords.com/range/'+digest[:5],headers={'Add-Padding':'true','User-Agent':'Burnsley-CMS'})
            with urllib.request.urlopen(req,timeout=5) as response: entries=response.read(500000).decode('ascii').splitlines()
            if any(line.split(':')[0]==digest[5:] and int(line.split(':')[1])>0 for line in entries): return 'This password has appeared in a data breach. Choose another.'
        except Exception: raise PasswordCheckUnavailable('Password safety check unavailable. Try again later.')
    return None

@endpoint(['POST'],False)
def sign_in(request,data):
    email=data.get('email',''); password=data.get('password','')
    if not isinstance(email,str) or not isinstance(password,str) or len(email)>254 or len(password)>128: return error(request,401,'Email or password is incorrect.')
    email=email.strip().lower()
    throttle=limited(request,'ip:'+request.META.get('REMOTE_ADDR',''),10,300)
    if throttle: return throttle
    key='fail:'+email; wait=bucket(key,5,900,False)
    if wait:
        r=error(request,429,'Too many requests. Try again later.','rate_limited'); r['Retry-After']=str(wait); return r
    user=authenticate(request,username=email,password=password)
    if user is None:
        bucket(key,5,900); audit(request,'sign_in_failure',hashlib.sha256(email.encode()).hexdigest(),outcome='failure'); return error(request,401,'Email or password is incorrect.')
    RateBucket.objects.filter(pk=hashlib.sha256(key.encode()).hexdigest()).delete()
    login(request,user); request.session.cycle_key(); request.session['started']=request.session['seen']=time.time(); audit(request,'sign_in',user.pk)
    return JsonResponse(session(request))
@endpoint(['GET'],True,True)
def get_session(request,data): return JsonResponse(session(request))
@endpoint(['POST'],False)
def sign_out(request,data):
    if request.user.is_authenticated: audit(request,'sign_out')
    logout(request); response=HttpResponse(status=204); response['Clear-Site-Data']='"cache", "cookies"'; return response
@endpoint(['POST'],True,True)
def change_password(request,data):
    throttle=limited(request,'change:'+str(request.user.pk),5,900)
    if throttle: return throttle
    current=data.get('currentPassword'); new=data.get('newPassword'); user=request.user
    if not isinstance(current,str) or not user.check_password(current): return error(request,422,'Check your password.',fields={'currentPassword':['That password is incorrect.']})
    try: reason=valid_password(new,user.email)
    except PasswordCheckUnavailable: return error(request,503,'Password safety check unavailable. Try again later.')
    if reason or new==current: return error(request,422,'Choose another password.',fields={'newPassword':[reason or 'Choose a different password.']})
    with transaction.atomic():
        lock_admin_mutations(); user=AdminAccount.objects.select_for_update().get(pk=user.pk)
        if not user.check_password(current): return error(request,409,'Account password has changed. Sign in again.')
        user.set_password(new); user.must_change_password=False; user.save(update_fields=['password','must_change_password']); audit(request,'password_changed',user.pk)
    update_session_auth_hash(request,user)
    return HttpResponse(status=204)

def temporary_password(): return secrets.token_urlsafe(24)
def lock_admin_mutations():
    AdminMutationLock.objects.get_or_create(pk=1); AdminMutationLock.objects.select_for_update().get(pk=1)
@endpoint(['GET','POST'])
def users(request,data):
    if request.method=='GET':
        try: page=max(1,int(request.GET.get('page',1))); size=min(100,max(1,int(request.GET.get('pageSize',20))))
        except ValueError: return error(request,400,'Invalid pagination.')
        qs=AdminAccount.objects.filter(is_active=True).order_by('name','id'); search=request.GET.get('search','')[:254]
        if search:
            from django.db.models import Q
            qs=qs.filter(Q(name__icontains=search)|Q(email__icontains=search))
        return JsonResponse({'items':[person(u) for u in qs[(page-1)*size:page*size]],'total':qs.count(),'page':page,'pageSize':size})
    throttle=limited(request,'create:'+str(request.user.pk),20,86400)
    if throttle: return throttle
    name=data.get('name',''); email=data.get('email','')
    if not isinstance(name,str) or not name.strip() or len(name)>120: return error(request,422,'Invalid name.',fields={'name':['Enter a name up to 120 characters.']})
    try:
        if not isinstance(email,str) or len(email)>254: raise ValidationError('Invalid email')
        email=email.strip().lower(); validate_email(email)
    except ValidationError: return error(request,422,'Invalid email.',fields={'email':['Enter a valid email.']})
    if data.get('role','admin')!='admin': return error(request,422,'Only administrators are supported.',fields={'role':['Must be admin.']})
    password=temporary_password()
    try:
        with transaction.atomic():
            lock_admin_mutations(); user=AdminAccount.objects.create_user(email,password,name=name.strip()); audit(request,'admin_created',user.pk)
    except IntegrityError: return error(request,422,'Email already in use.',fields={'email':['Email already in use.']})
    return JsonResponse({'user':person(user),'temporaryPassword':password},status=201)
@endpoint(['POST'])
def reset(request,data,id):
    if request.user.pk==id: return error(request,409,'Use change password for your own account.','self_reset')
    throttle=limited(request,'reset:'+str(id),3,3600)
    if throttle: return throttle
    with transaction.atomic():
        lock_admin_mutations(); user=AdminAccount.objects.filter(pk=id,is_active=True).first()
        if not user: return error(request,404,'Administrator not found.')
        password=temporary_password(); user.set_password(password); user.must_change_password=True; user.save(update_fields=['password','must_change_password']); audit(request,'admin_password_reset',id)
    return JsonResponse({'temporaryPassword':password})
@endpoint(['DELETE'])
def remove(request,data,id):
    if request.user.pk==id: return error(request,409,'Cannot remove your own account.','self_removal')
    with transaction.atomic():
        lock_admin_mutations(); user=AdminAccount.objects.filter(pk=id,is_active=True).first()
        if not user: return error(request,404,'Administrator not found.')
        if AdminAccount.objects.filter(is_active=True).count()<=1: return error(request,409,'Cannot remove last administrator.','last_admin')
        user.delete(); audit(request,'admin_removed',id)
    return HttpResponse(status=204)
def health(request):
    with connection.cursor() as cursor: cursor.execute('SELECT 1')
    return JsonResponse({'status':'ok'})
def not_found(request,exception): return error(request,404,'Not found.')
def server_error(request): return error(request,500,'Something went wrong on our side.')
def bad_request(request,exception): return error(request,400,'Invalid request.')
