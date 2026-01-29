from django import forms
from .models import VideoSubido

class VideoUploadForm(forms.ModelForm):
    archivo_video = forms.FileField(label="Selecciona tu video", widget=forms.FileInput(attrs={'class': 'form-control', 'accept': 'video/*'}))

    class Meta:
        model = VideoSubido
        fields = ['titulo', 'descripcion', 'estado']
        widgets = {
            'titulo': forms.TextInput(attrs={'class': 'form-control'}),
            'descripcion': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'estado': forms.Select(attrs={'class': 'form-select'}),
        }