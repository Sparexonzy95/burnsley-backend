import time, uuid, ipaddress
from django.conf import settings
from django.contrib.auth import logout
from django.http import JsonResponse, HttpResponse
from django.utils.cache import patch_vary_headers

def error(request, status, message, code=None, fields=None):
    data = {'message':message,'requestId':getattr(request,'request_id','')}
    if code: data['code']=code
    if fields: data['fieldErrors']=fields
    return JsonResponse(data,status=status)
def _allowed_origins():
    origins=set(getattr(settings,'CMS_ORIGINS',[]) or [])
    single=getattr(settings,'CMS_ORIGIN','')
    if single: origins.add(single.rstrip('/'))
    return origins

class ApiMiddleware:
    def __init__(self,get_response): self.get_response=get_response
    def __call__(self,request):
        request.request_id=str(uuid.uuid4())
        if settings.TRUST_PROXY_IP:
            candidate=request.headers.get('X-Forwarded-For','')
            try: request.META['REMOTE_ADDR']=str(ipaddress.ip_address(candidate))
            except ValueError: pass
        origin=request.headers.get('Origin')
        allowed_origin=bool(origin and origin.rstrip('/') in _allowed_origins())
        webhook=request.path=='/public/enquiries'
        if webhook and origin:
            response=error(request,403,'Server-to-server only.')
        elif request.method=='OPTIONS':
            response=HttpResponse(status=204) if allowed_origin else error(request,403,'Origin not permitted.')
        elif not webhook and request.method in ('POST','PATCH','DELETE') and (not allowed_origin or request.headers.get('X-Requested-With')!='burnsley-cms'):
            response=error(request,403,'Request origin not permitted.','csrf_failed')
        else:
            response=self.get_response(request)
        if not webhook and allowed_origin:
            response['Access-Control-Allow-Origin']=origin
            response['Access-Control-Allow-Credentials']='true'
            response['Access-Control-Allow-Methods']='GET, POST, PATCH, DELETE, OPTIONS'
            response['Access-Control-Allow-Headers']='Content-Type, X-Requested-With, Accept, If-Match'
            response['Access-Control-Expose-Headers']='Retry-After, X-Request-Id'
            patch_vary_headers(response, ['Origin','Cookie'])
        if not response.has_header('Cache-Control') or settings.SESSION_COOKIE_NAME in request.COOKIES: response['Cache-Control']='no-store'
        if response.status_code>=400 and not response.get('Content-Type','').startswith('application/json'):
            previous=response; response=error(request,previous.status_code,'Request could not be completed.' if previous.status_code<500 else 'Something went wrong on our side.')
            for key,value in previous.items():
                if key.lower() not in ('content-type','content-length'): response[key]=value
            response.cookies=previous.cookies
        response['X-Request-Id']=request.request_id
        response['X-Content-Type-Options']='nosniff'
        response['Referrer-Policy']='no-referrer'
        return response
class SessionGuard:
    def __init__(self,get_response): self.get_response=get_response
    def __call__(self,request):
        if request.path.startswith('/public/'): return self.get_response(request)
        if request.user.is_authenticated:
            now=time.time(); start=request.session.get('started',0); seen=request.session.get('seen',0)
            if now-start>=settings.ABSOLUTE_TIMEOUT or now-seen>=settings.IDLE_TIMEOUT:
                logout(request)
                if request.path!='/auth/sign-out': return error(request,401,'Session expired.','session_expired')
            else: request.session['seen']=now
        return self.get_response(request)
