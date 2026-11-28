from django.urls import path
from django.conf import settings
from django.contrib.auth import views as auth_views
from django.views.static import serve

from . import views

app_name = 'learning'

urlpatterns = [
    path('', views.home, name='home'),
    path('accounts/signup/', views.signup, name='signup'),
    path(
        'accounts/login/',
        auth_views.LoginView.as_view(
            template_name='learning/account_form.html',
            extra_context={'page_title': 'Log in', 'submit_label': 'Log in'},
        ),
        name='login',
    ),
    path('accounts/logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('science/', views.science, name='science'),
    path('schedule/', views.schedule, name='schedule'),
    path('schedule/google/connect/', views.google_connect, name='google_connect'),
    path('schedule/google/callback/', views.google_callback, name='google_callback'),
    path('schedule/google/disconnect/', views.google_disconnect, name='google_disconnect'),
    path('solar-system.html', views.solar_system, name='solar_system'),
    path(
        'assets/<path:path>',
        serve,
        {'document_root': settings.BASE_DIR / 'assets'},
        name='assets',
    ),
]
