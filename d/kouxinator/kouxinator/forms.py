"""Formularios de gestión de usuarios."""
from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.files.base import ContentFile
from PIL import Image
import io
from usuarios.models import Rol, PerfilUsuario


class UserCreateForm(forms.ModelForm):
    """Formulario para crear un usuario nuevo."""
    password1 = forms.CharField(
        label='Contraseña',
        widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
    )
    password2 = forms.CharField(
        label='Confirmar contraseña',
        widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
    )
    rol = forms.ModelChoiceField(
        queryset=Rol.objects.all(),
        required=False,
        label='Rol',
        empty_label='— Sin rol —',
    )
    avatar = forms.ImageField(
        required=False,
        label='Avatar',
        help_text='Mín. 100×100 px. Podrás ajustar y recortar la imagen antes de guardar.',
        widget=forms.FileInput(attrs={'accept': 'image/*', 'class': 'w-full border border-slate-300 rounded-xl px-4 py-2.5 text-sm'}),
    )

    class Meta:
        model = User
        fields = ['username', 'first_name', 'last_name', 'email']
        labels = {
            'username': 'Usuario',
            'first_name': 'Nombre',
            'last_name': 'Apellido',
            'email': 'Email',
        }

    def clean_avatar(self):
        """Valida el archivo avatar."""
        avatar = self.cleaned_data.get('avatar')
        if not avatar:
            return avatar
        
        # Validar extensión
        if not avatar.name.lower().endswith('.webp'):
            raise forms.ValidationError('Solo se permiten archivos WebP. Por favor, convierte tu imagen a WebP.')
        
        # Validar que sea una imagen WebP válida
        try:
            img = Image.open(avatar)
            if img.format != 'WEBP':
                raise forms.ValidationError('El archivo debe ser una imagen WebP válida.')
            
            width, height = img.size
            
            # Validar tamaño mínimo
            if width < 100 or height < 100:
                raise forms.ValidationError('El avatar debe tener al menos 100×100 px.')
                
        except Image.UnidentifiedImageError:
            raise forms.ValidationError('No se pudo procesar la imagen. Asegúrate de que sea un WebP válido.')
        except forms.ValidationError:
            raise
        except Exception as e:
            raise forms.ValidationError(f'Error procesando la imagen: {str(e)}')
        
        return avatar

    def clean_password2(self):
        p1 = self.cleaned_data.get('password1')
        p2 = self.cleaned_data.get('password2')
        if p1 and p2 and p1 != p2:
            raise forms.ValidationError('Las contraseñas no coinciden.')
        if p1:
            validate_password(p1)
        return p2

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data['password1'])
        if commit:
            user.save()
            self._assign_role_and_avatar(user)
        return user

    def _assign_role_and_avatar(self, user):
        """Asigna el rol y el avatar al perfil del usuario."""
        rol = self.cleaned_data.get('rol')
        avatar = self.cleaned_data.get('avatar')
        
        perfil, _ = PerfilUsuario.objects.get_or_create(user=user)
        perfil.rol = rol
        
        if avatar:
            perfil.avatar = self._process_avatar(avatar)
        
        perfil.save()

    @staticmethod
    def _process_avatar(avatar_file):
        """Auto-escala el avatar a máximo 720p y lo convierte a WebP."""
        try:
            avatar_file.seek(0)
            img = Image.open(avatar_file)
            
            # Convertir a RGB si es necesario
            if img.mode in ('RGBA', 'P', 'LA', 'PA'):
                background = Image.new('RGB', img.size, (255, 255, 255))
                if img.mode == 'P':
                    img = img.convert('RGBA')
                background.paste(img, mask=img.split()[-1] if img.mode == 'RGBA' else None)
                img = background
            elif img.mode != 'RGB':
                img = img.convert('RGB')
            
            # Escalar si es más grande que 720p
            max_size = 720
            if img.width > max_size or img.height > max_size:
                img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
            
            # Guardar como WebP
            output = io.BytesIO()
            img.save(output, format='WEBP', quality=85)
            output.seek(0)
            
            # Retornar como ContentFile
            filename = avatar_file.name.rsplit('.', 1)[0] + '.webp'
            return ContentFile(output.getvalue(), name=filename)
        
        except Exception as e:
            raise forms.ValidationError(f'Error procesando la imagen: {str(e)}')


class UserEditForm(forms.ModelForm):
    """Formulario para editar un usuario existente."""
    password1 = forms.CharField(
        label='Nueva contraseña',
        widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
        required=False,
        help_text='Dejar en blanco para mantener la contraseña actual.',
    )
    password2 = forms.CharField(
        label='Confirmar contraseña',
        widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
        required=False,
    )
    rol = forms.ModelChoiceField(
        queryset=Rol.objects.all(),
        required=False,
        label='Rol',
        empty_label='— Sin rol —',
    )
    avatar = forms.ImageField(
        required=False,
        label='Avatar',
        help_text='Mín. 100×100 px. Podrás ajustar y recortar la imagen antes de guardar.',
        widget=forms.FileInput(attrs={'accept': 'image/*'}),
    )
    is_active = forms.BooleanField(required=False, label='Activo')

    class Meta:
        model = User
        fields = ['username', 'first_name', 'last_name', 'email', 'is_active']
        labels = {
            'username': 'Usuario',
            'first_name': 'Nombre',
            'last_name': 'Apellido',
            'email': 'Email',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            try:
                self.initial['rol'] = self.instance.perfil.rol_id
            except PerfilUsuario.DoesNotExist:
                pass

    def clean_avatar(self):
        """Valida el archivo avatar."""
        avatar = self.cleaned_data.get('avatar')
        if not avatar:
            return avatar
        
        try:
            img = Image.open(avatar)
            width, height = img.size
            
            # Validar tamaño mínimo
            if width < 100 or height < 100:
                raise forms.ValidationError('El avatar debe tener al menos 100×100 px.')
                
        except forms.ValidationError:
            raise
        except Exception as e:
            raise forms.ValidationError(f'No se pudo procesar la imagen: {str(e)}')
        finally:
            avatar.seek(0)
        
        return avatar

    def clean_password2(self):
        p1 = self.cleaned_data.get('password1')
        p2 = self.cleaned_data.get('password2')
        if p1 and p2 and p1 != p2:
            raise forms.ValidationError('Las contraseñas no coinciden.')
        if p1:
            validate_password(p1)
        return p2

    def save(self, commit=True):
        user = super().save(commit=False)
        password = self.cleaned_data.get('password1')
        if password:
            user.set_password(password)
        if commit:
            user.save()
            self._assign_role_and_avatar(user)
        return user

    def _assign_role_and_avatar(self, user):
        """Asigna el rol y el avatar al perfil del usuario."""
        rol = self.cleaned_data.get('rol')
        avatar = self.cleaned_data.get('avatar')
        
        perfil, _ = PerfilUsuario.objects.get_or_create(user=user)
        perfil.rol = rol
        
        if avatar:
            perfil.avatar = UserCreateForm._process_avatar(avatar)
        
        perfil.save()
