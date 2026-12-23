from debug_toolbar.toolbar import debug_toolbar_urls
from django.contrib import admin
from django.urls import include, path


urlpatterns = [
    path('admin/', admin.site.urls),
    path('auth/', include('users.urls')),
    path('capital/', include('capital.urls')),
    path('', include('daystats.urls')),
] + debug_toolbar_urls()
