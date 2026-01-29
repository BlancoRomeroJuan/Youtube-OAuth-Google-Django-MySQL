from django.shortcuts import render, redirect, get_object_or_404
from django.conf import settings
from django.contrib.auth import login, logout
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from .models import VideoGuardado

# Librerías de Google
import google_auth_oauthlib.flow
from googleapiclient.discovery import build
import requests

import os
from django.core.files.storage import FileSystemStorage
from googleapiclient.http import MediaFileUpload
from .forms import VideoUploadForm
from .models import VideoSubido

# --- AUTHENTICATION VIEWS ---

def login_view(request):
    if request.user.is_authenticated:
        return redirect('inicio')
    return render(request, 'login.html')

def google_login(request):
    # Inicia el flujo OAuth
    flow = google_auth_oauthlib.flow.Flow.from_client_secrets_file(
        settings.GOOGLE_CLIENT_SECRETS_FILE,
        scopes=settings.SCOPES
    )
    flow.redirect_uri = 'http://localhost:8000/oauth/callback/'
    
    authorization_url, state = flow.authorization_url(
        access_type='offline',
        include_granted_scopes='true'
    )
    
    # Guardamos el estado para verificarlo después
    request.session['state'] = state
    return redirect(authorization_url)

def google_callback(request):
    state = request.session.get('state')
    flow = google_auth_oauthlib.flow.Flow.from_client_secrets_file(
        settings.GOOGLE_CLIENT_SECRETS_FILE,
        scopes=settings.SCOPES,
        state=state
    )
    flow.redirect_uri = 'http://localhost:8000/oauth/callback/'

    # Intercambia el código por tokens
    flow.fetch_token(authorization_response=request.build_absolute_uri())
    credentials = flow.credentials

    # Obtenemos info del usuario para el Login de Django
    session = requests.session()
    cached_session = requests.adapters.HTTPAdapter(max_retries=3)
    session.mount('https://', cached_session)
    
    user_info_service = build('oauth2', 'v2', credentials=credentials)
    user_info = user_info_service.userinfo().get().execute()
    
    email = user_info.get('email')
    first_name = user_info.get('given_name', '')
    
    # Lógica de Login/Registro automático
    if email:
        user, created = User.objects.get_or_create(username=email, defaults={'email': email, 'first_name': first_name})
        login(request, user)
        
        # Guardamos las credenciales en sesión para usarlas en la API de YouTube
        request.session['credentials'] = {
            'token': credentials.token,
            'refresh_token': credentials.refresh_token,
            'token_uri': credentials.token_uri,
            'client_id': credentials.client_id,
            'client_secret': credentials.client_secret,
            'scopes': credentials.scopes
        }
        return redirect('inicio')
    
    return redirect('login')

def logout_view(request):
    logout(request)
    return redirect('login')

# --- APP VIEWS ---

def get_youtube_service(request):
    # Reconstruye las credenciales desde la sesión
    creds_data = request.session.get('credentials')
    if not creds_data:
        return None
    
    from google.oauth2.credentials import Credentials
    creds = Credentials(**creds_data)
    return build('youtube', 'v3', credentials=creds)

@login_required
def inicio(request):
    return render(request, 'inicio.html')

@login_required
def buscar_video(request):
    resultados = []
    query = request.GET.get('q')
    
    if query:
        youtube = get_youtube_service(request)
        if youtube:
            try:
                # Buscamos videos
                request_search = youtube.search().list(
                    part="snippet",
                    maxResults=9,
                    q=query,
                    type="video",
                    videoEmbeddable='true'
                )
                response = request_search.execute()
                
                for item in response['items']:
                    video = {
                        'id': item['id']['videoId'],
                        'titulo': item['snippet']['title'],
                        'descripcion': item['snippet']['description'],
                        'thumbnail': item['snippet']['thumbnails']['high']['url'],
                        'canal': item['snippet']['channelTitle'],
                    }
                    resultados.append(video)
            except Exception as e:
                messages.error(request, f"Error con la API de YouTube: {e}")
        else:
            return redirect('google_login')

    return render(request, 'buscar.html', {'resultados': resultados, 'query': query})

@login_required
def guardar_video(request):
    if request.method == 'POST':
        # Obtenemos datos del formulario oculto
        video_id = request.POST.get('video_id')
        titulo = request.POST.get('titulo')
        canal = request.POST.get('canal')
        descripcion = request.POST.get('descripcion')
        miniatura = request.POST.get('miniatura')
        
        # Guardamos en MySQL
        VideoGuardado.objects.get_or_create(
            user=request.user,
            video_id=video_id,
            defaults={
                'titulo': titulo,
                'canal': canal,
                'descripcion': descripcion,
                'miniatura_url': miniatura
            }
        )
        messages.success(request, 'Video guardado correctamente.')
        return redirect('mi_lista')
        
    return redirect('inicio')

@login_required
def mi_lista(request):
    videos = VideoGuardado.objects.filter(user=request.user).order_by('-fecha_guardado')
    return render(request, 'mi_lista.html', {'videos': videos})

@login_required
def eliminar_video(request, video_id):
    video = get_object_or_404(VideoGuardado, id=video_id, user=request.user)
    video.delete()
    messages.warning(request, 'Video eliminado de tu lista.')
    return redirect('mi_lista')

@login_required
def subir_video_youtube(request):
    if request.method == 'POST':
        form = VideoUploadForm(request.POST, request.FILES)
        if form.is_valid():
            video_file = request.FILES['archivo_video']
            
            # 1. Guardar archivo temporalmente
            fs = FileSystemStorage()
            filename = fs.save(video_file.name, video_file)
            filepath = fs.path(filename)
            
            # Inicializamos 'media' como None para evitar errores en el finally
            media = None

            try:
                youtube = get_youtube_service(request)
                if not youtube:
                    return redirect('google_login')

                # 2. Configurar metadatos
                body = {
                    'snippet': {
                        'title': form.cleaned_data['titulo'],
                        'description': form.cleaned_data['descripcion'],
                        'tags': ['TubeManager', 'Django'],
                        'categoryId': '22'
                    },
                    'status': {
                        'privacyStatus': form.cleaned_data['estado']
                    }
                }

                # 3. Preparar la subida
                media = MediaFileUpload(filepath, chunksize=-1, resumable=True)
                
                request_upload = youtube.videos().insert(
                    part=','.join(body.keys()),
                    body=body,
                    media_body=media
                )
                
                response = request_upload.execute()
                
                # 4. Guardar referencia en DB
                VideoSubido.objects.create(
                    user=request.user,
                    video_id=response['id'],
                    titulo=form.cleaned_data['titulo'],
                    descripcion=form.cleaned_data['descripcion'],
                    estado=form.cleaned_data['estado']
                )
                
                messages.success(request, f"Video subido con éxito! ID: {response['id']}")
                return redirect('mis_subidos')

            except Exception as e:
                messages.error(request, f"Error al subir: {e}")
            
            finally:
                # --- CORRECCIÓN PARA WINDOWS (WinError 32) ---
                # Cerramos explícitamente el flujo del archivo de la librería de Google
                if media and hasattr(media, 'stream'):
                    try:
                        media.stream().close()
                    except Exception:
                        pass
                
                # Intentamos borrar el archivo. Si falla, lo ignoramos para no romper la app.
                if os.path.exists(filepath):
                    try:
                        os.remove(filepath)
                    except PermissionError:
                        print(f"Advertencia: No se pudo borrar el archivo temporal {filepath} (bloqueado por Windows).")

    else:
        form = VideoUploadForm()

    return render(request, 'subir_video.html', {'form': form})

@login_required
def mis_subidos(request):
    videos = VideoSubido.objects.filter(user=request.user).order_by('-fecha_subida')
    return render(request, 'mis_subidos.html', {'videos': videos})

@login_required
def cambiar_estado_video(request, db_id):
    """Cambia de Privado a Público o viceversa"""
    video_local = get_object_or_404(VideoSubido, id=db_id, user=request.user)
    
    if request.method == 'POST':
        nuevo_estado = request.POST.get('nuevo_estado')
        
        youtube = get_youtube_service(request)
        try:
            # Actualizar en YouTube
            youtube.videos().update(
                part='status',
                body={
                    'id': video_local.video_id,
                    'status': {'privacyStatus': nuevo_estado}
                }
            ).execute()
            
            # Actualizar en Django
            video_local.estado = nuevo_estado
            video_local.save()
            messages.success(request, "Privacidad actualizada correctamente.")
            
        except Exception as e:
            messages.error(request, f"Error actualizando en YouTube: {e}")
            
    return redirect('mis_subidos')

@login_required
def borrar_video_subido(request, db_id):
    """Borra el video de YouTube y de la base de datos"""
    video_local = get_object_or_404(VideoSubido, id=db_id, user=request.user)
    
    youtube = get_youtube_service(request)
    try:
        # Borrar de YouTube
        youtube.videos().delete(id=video_local.video_id).execute()
        
        # Borrar de Django
        video_local.delete()
        messages.success(request, "Video eliminado de YouTube y de tu registro.")
        
    except Exception as e:
        messages.error(request, f"No se pudo borrar de YouTube (quizás ya no existe), pero se eliminará localmente. Error: {e}")
        video_local.delete()
        
    return redirect('mis_subidos')