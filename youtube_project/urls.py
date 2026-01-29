from django.contrib import admin
from django.urls import path
from core import views

urlpatterns = [
    path('admin/', admin.site.urls),
    
    # Auth
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('oauth/login/', views.google_login, name='google_login'),
    path('oauth/callback/', views.google_callback, name='google_callback'),
    
    # App
    path('', views.inicio, name='inicio'),
    path('buscar/', views.buscar_video, name='buscar'),
    path('guardar/', views.guardar_video, name='guardar_video'),
    path('mi-lista/', views.mi_lista, name='mi_lista'),
    path('eliminar/<int:video_id>/', views.eliminar_video, name='eliminar_video'),
    
    path('subir/', views.subir_video_youtube, name='subir_video'),
    path('mis-videos/', views.mis_subidos, name='mis_subidos'),
    path('mis-videos/actualizar/<int:db_id>/', views.cambiar_estado_video, name='actualizar_estado'),
    path('mis-videos/borrar/<int:db_id>/', views.borrar_video_subido, name='borrar_subido'),
]