import re, unicodedata
from urllib.parse import urlsplit
from django.core.validators import validate_email
from django.core.exceptions import ValidationError

class Invalid(Exception):
    def __init__(self, fields): self.fields=fields

class Check:
    def __init__(self): self.errors={}
    def fail(self,key,msg): self.errors.setdefault(key,[]).append(msg)
    def text(self,v,key,maxlen=10000,minlen=0):
        if not isinstance(v,str): self.fail(key,'Expected text.'); return ''
        v=unicodedata.normalize('NFC',v).strip()
        if any((unicodedata.category(c)=='Cc' and c not in '\n\t') or unicodedata.category(c)=='Cs' for c in v): self.fail(key,'Invalid control character.')
        if not minlen<=len(v)<=maxlen: self.fail(key,f'Use {minlen}–{maxlen} characters.')
        return v
    def obj(self,v,key):
        if not isinstance(v,dict): self.fail(key,'Expected object.'); return {}
        return v
    def arr(self,v,key,maxlen=100,minlen=0):
        if not isinstance(v,list) or not minlen<=len(v)<=maxlen: self.fail(key,'Invalid list length or type.'); return []
        return v
    def choice(self,v,key,choices):
        if v not in choices: self.fail(key,'Choose a valid value.')
        return v
    def boolean(self,v,key):
        if not isinstance(v,bool): self.fail(key,'Expected boolean.')
        return False if not isinstance(v,bool) else v
    def email(self,v,key):
        v=self.text(v,key,254,1).lower()
        try: validate_email(v)
        except ValidationError: self.fail(key,'Enter a valid email.')
        return v
    def link(self,v,key,relative=True):
        v=self.text(v,key,2000,1)
        try:
            p=urlsplit(v)
            ok=(p.scheme=='https' and bool(p.hostname) and not p.username and not p.password) or (relative and v.startswith('/') and not v.startswith('//') and not p.scheme and not p.netloc)
        except ValueError: ok=False
        if not ok or '\\' in v or any(c.isspace() for c in v): self.fail(key,'Enter a safe HTTPS URL or permitted site path.')
        return v
    def done(self):
        if self.errors: raise Invalid(self.errors)
