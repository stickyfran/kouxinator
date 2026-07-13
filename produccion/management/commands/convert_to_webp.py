import os
from django.core.management.base import BaseCommand
from koux_flexible.utils import process_and_convert_image
from produccion.models import Insumo, ImagenComprobanteCompra, Modelo, ConfiguracionSistema
from usuarios.models import PerfilUsuario
from ventas.models import ImagenPedido

class Command(BaseCommand):
    help = 'Retroactively converts existing images to WebP format and deletes the original files.'

    def handle(self, *args, **options):
        self.stdout.write("Starting conversion of images to WebP...")
        
        # 1. Insumo
        self.convert_model_field(Insumo, 'imagen')
        
        # 2. ImagenComprobanteCompra
        self.convert_model_field(ImagenComprobanteCompra, 'imagen')
        
        # 3. Modelo
        self.convert_model_field(Modelo, 'imagen')
        self.convert_model_field(Modelo, 'imagen_produccion')
        
        # 4. ConfiguracionSistema
        self.convert_model_field(ConfiguracionSistema, 'logo')
        
        # 5. PerfilUsuario
        self.convert_model_field(PerfilUsuario, 'avatar')
        
        # 6. ImagenPedido
        self.convert_model_field(ImagenPedido, 'imagen')
        
        self.stdout.write(self.style.SUCCESS("WebP conversion completed successfully."))

    def convert_model_field(self, model, field_name):
        self.stdout.write(f"Processing model {model.__name__}, field: {field_name}...")
        
        instances = model.objects.exclude(**{f"{field_name}": ""}).exclude(**{f"{field_name}__isnull": True})
        
        count = 0
        for obj in instances:
            field = getattr(obj, field_name)
            if not field or not field.name:
                continue
                
            if field.name.lower().endswith('.webp'):
                continue
                
            self.stdout.write(f"  Converting {obj} ({field.name})...")
            try:
                success = process_and_convert_image(field)
                if success:
                    obj.save(update_fields=[field_name])
                    count += 1
            except Exception as e:
                self.stdout.write(self.style.ERROR(f"    Failed to convert: {e}"))
                
        self.stdout.write(f"Finished {model.__name__} ({field_name}). Converted {count} files.")
