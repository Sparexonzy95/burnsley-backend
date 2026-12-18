import os
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent.parent
DEBUG = os.getenv('DJANGO_DEBUG') == '1'
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', '')
if not SECRET_KEY or (not DEBUG and len(SECRET_KEY) < 50):
    raise RuntimeError('Configure DJANGO_SECRET_KEY (at least 50 characters in production).')
ALLOWED_HOSTS = [x.strip() for x in os.getenv('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1,104.237.5.144,api.burnsleytechnologies.com,burnsleytechnologies.com,api.burnsley.com,burnsley.com').split(',') if x.strip()]
DEFAULT_CMS_ORIGINS = ','.join([
    'http://localhost:5173',
    'http://127.0.0.1:5173',
    'http://localhost:3000',
    'http://127.0.0.1:3000',
    'https://104.237.5.144:8445',
    'https://cms.burnsleytechnologies.com',
    'https://burnsleytechnologies.com',
    'https://www.burnsleytechnologies.com',
    'https://cms.burnsley.com',
    'https://burnsley.com',
    'https://www.burnsley.com',
    'https://cms.burnsley.co.uk',
    'https://burnsley.co.uk',
    'https://www.burnsley.co.uk',
])
CMS_ORIGIN = os.getenv('CMS_ORIGIN', 'http://localhost:5173' if DEBUG else '')
CMS_ORIGINS = [x.strip().rstrip('/') for x in os.getenv('CMS_ORIGINS', DEFAULT_CMS_ORIGINS).split(',') if x.strip()]
if CMS_ORIGIN and CMS_ORIGIN.rstrip('/') not in CMS_ORIGINS:
    CMS_ORIGINS.append(CMS_ORIGIN.rstrip('/'))
if not DEBUG and CMS_ORIGIN and not CMS_ORIGIN.startswith('https://'):
    raise RuntimeError('Configure HTTPS CMS_ORIGIN.')
ROOT_URLCONF = 'config.urls'
INSTALLED_APPS = ['django.contrib.auth','django.contrib.contenttypes','django.contrib.sessions','apps.accounts']
MIDDLEWARE = ['apps.accounts.middleware.ApiMiddleware','django.middleware.security.SecurityMiddleware','django.contrib.sessions.middleware.SessionMiddleware','django.contrib.auth.middleware.AuthenticationMiddleware','apps.accounts.middleware.SessionGuard']
AUTH_USER_MODEL = 'accounts.AdminAccount'
DATABASES = {'default': {'ENGINE':'django.db.backends.sqlite3','NAME':BASE_DIR/'db.sqlite3'}}
if os.getenv('POSTGRES_HOST'):
    DATABASES['default'] = {'ENGINE':'django.db.backends.postgresql','HOST':os.environ['POSTGRES_HOST'],'NAME':os.environ['POSTGRES_DB'],'USER':os.environ['POSTGRES_USER'],'PASSWORD':os.environ['POSTGRES_PASSWORD'],'PORT':os.getenv('POSTGRES_PORT','5432')}
elif not DEBUG:
    raise RuntimeError('Production requires PostgreSQL.')
PASSWORD_HASHERS = ['django.contrib.auth.hashers.Argon2PasswordHasher']
SESSION_ENGINE = 'django.contrib.sessions.backends.db'
SESSION_COOKIE_NAME = 'burnsley_dev_session' if DEBUG else '__Host-burnsley_session'
SESSION_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = os.getenv('SESSION_COOKIE_SAMESITE', 'None' if not DEBUG else 'Lax')
SESSION_COOKIE_PATH = '/'
SESSION_COOKIE_AGE = 43200
SESSION_SAVE_EVERY_REQUEST = False
IDLE_TIMEOUT = 1800
ABSOLUTE_TIMEOUT = 43200
DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024
SECURE_SSL_REDIRECT = not DEBUG
SECURE_HSTS_SECONDS = 63072000 if not DEBUG else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = not DEBUG
SECURE_REFERRER_POLICY = 'no-referrer'
# Enable only behind a proxy that strips and replaces the incoming header.
if os.getenv('TRUST_TLS_PROXY') == '1':
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO','https')
USE_TZ = True
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
WSGI_APPLICATION = 'config.wsgi.application'
INSTALLED_APPS += ['apps.cms']
MEDIA_ROOT = Path(os.getenv('MEDIA_ROOT',str(BASE_DIR/'uploads')))
MEDIA_ORIGIN = os.getenv('MEDIA_ORIGIN','http://localhost:8081' if DEBUG else '')
if not DEBUG and (not MEDIA_ORIGIN.startswith('https://') or MEDIA_ORIGIN.rstrip('/')==CMS_ORIGIN.rstrip('/')):
    raise RuntimeError('Configure a separate HTTPS MEDIA_ORIGIN.')
ENQUIRY_TOKEN_HASHES = [x.strip().lower() for x in os.getenv('ENQUIRY_TOKEN_HASHES','').split(',') if x.strip()]
TRUST_WEBSITE_IP = os.getenv('TRUST_WEBSITE_IP')=='1'
INSIGHT_CATEGORIES = os.getenv('INSIGHT_CATEGORIES','Technology & Innovation,Fleet Intelligence,Fleet Technology,Business Infrastructure,Software & Digital Solutions,Industry Perspectives,Company News / Partnerships,Client Applications,Company News,Events,Industry & Publications,Industry Engagement,Partnerships & Digital Skills,Professional Development,Training & Development,Partnerships').split(',')
MAIL_ENABLED = os.getenv('MAIL_ENABLED')=='1'
MAIL_API_KEY = os.getenv('MAIL_API_KEY','')
MAIL_FROM = os.getenv('MAIL_FROM','')
if MAIL_ENABLED and not (MAIL_API_KEY and MAIL_FROM): raise RuntimeError('Configure dedicated transactional mail credentials.')
FILE_UPLOAD_MAX_MEMORY_SIZE = 1024*1024
DATA_UPLOAD_MAX_NUMBER_FIELDS = 100

# Password breach checks are enabled by default outside local development.
CHECK_BREACHED_PASSWORDS = os.getenv('CHECK_BREACHED_PASSWORDS','0' if DEBUG else '1')=='1'
if not DEBUG and not CHECK_BREACHED_PASSWORDS: raise RuntimeError('Production requires breached-password checking.')
SECURE_CONTENT_TYPE_NOSNIFF = True
API_ORIGIN = os.getenv('API_ORIGIN','http://localhost:8000' if DEBUG else '')
from urllib.parse import urlsplit
if not DEBUG:
    if not API_ORIGIN or not MEDIA_ORIGIN:
        raise RuntimeError('Configure HTTPS API_ORIGIN and MEDIA_ORIGIN.')
    origins=[urlsplit(x) for x in (API_ORIGIN,MEDIA_ORIGIN)]
    if any(o.scheme!='https' or not o.hostname or o.path not in ('','/') or o.query or o.fragment or o.username for o in origins) or len({o.netloc for o in origins})!=2:
        raise RuntimeError('Configure distinct HTTPS API and media origins.')
if any(len(x)!=64 or any(c not in '0123456789abcdef' for c in x) for x in ENQUIRY_TOKEN_HASHES):
    raise RuntimeError('ENQUIRY_TOKEN_HASHES must contain SHA-256 hex digests.')

# Only safe when API is inaccessible except through a proxy that replaces the header.
TRUST_PROXY_IP = os.getenv('TRUST_PROXY_IP')=='1'
