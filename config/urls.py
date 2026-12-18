from django.urls import path
from apps.accounts import views
urlpatterns=[path('healthz',views.health),path('auth/sign-in',views.sign_in),path('auth/session',views.get_session),path('auth/sign-out',views.sign_out),path('auth/password/change',views.change_password),path('users',views.users),path('users/<uuid:id>/password-reset',views.reset),path('users/<uuid:id>',views.remove)]
handler404=views.not_found
handler500=views.server_error
handler400=views.bad_request
from apps.cms import views as cms
for kind in ('insights','case-studies'):
    urlpatterns += [path(kind,cms.contents,{'kind':kind}),path(kind+'/<uuid:id>',cms.content_detail,{'kind':kind}),path('public/'+kind,cms.public_contents,{'kind':kind}),path('public/'+kind+'/<slug:slug>',cms.public_detail,{'kind':kind})]
    for action in ('publish','unpublish'):
        urlpatterns += [path(kind+'/<uuid:id>/'+action,cms.publish,{'kind':kind,'action':action})]
urlpatterns += [path('media',cms.media),path('media/<uuid:id>',cms.media_detail),path('media/<uuid:id>/usage',cms.media_usage),path('enquiries',cms.enquiries),path('enquiries/<uuid:id>',cms.enquiry_detail),path('public/enquiries',cms.intake),path('settings',cms.site_settings),path('public/settings',cms.public_settings),path('stats',cms.stats),path('schema/',cms.openapi_schema),path('docs/',cms.swagger_docs)]
