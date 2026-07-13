import io
import os
from PIL import Image
from django.core.files.base import ContentFile

def process_and_convert_image(image_field, max_size=720):
    """
    Resizes image (if larger than max_size) and converts it to WebP format.
    Does this in memory, modifying the image_field before saving the model.
    """
    if not image_field or not image_field.name:
        return False
        
    filename, ext = os.path.splitext(image_field.name)
    ext = ext.lower()
    
    # Skip if not a common image format (e.g. if it's already a webp and doesn't need resizing)
    if ext not in ['.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.gif', '.webp']:
        return False
        
    try:
        # Seek to beginning
        image_field.seek(0)
        img = Image.open(image_field)
        
        # Check if resize is needed
        needs_resize = max(img.size) > max_size
        is_webp = ext == '.webp'
        
        # If it is already webp and doesn't need resize, do nothing
        if is_webp and not needs_resize:
            return False
            
        # Keep track of old path to delete if we are converting
        old_path = None
        if hasattr(image_field, 'storage') and image_field.name:
            if image_field.storage.exists(image_field.name):
                # If it's a local storage, it has a path
                try:
                    old_path = image_field.path
                except NotImplementedError:
                    pass
            
        # Perform resize if needed
        if needs_resize:
            img.thumbnail((max_size, max_size), Image.LANCZOS)
            
        # Save to bytes in WebP format
        webp_io = io.BytesIO()
        img.save(webp_io, format='WEBP', quality=85)
        webp_io.seek(0)
        
        # Save the new file using image_field.save
        new_filename = f"{filename}.webp"
        image_field.save(new_filename, ContentFile(webp_io.read()), save=False)
        
        # Clean up old file if it was on disk and has a different name
        if old_path and os.path.exists(old_path) and not old_path.endswith('.webp'):
            try:
                os.remove(old_path)
            except OSError:
                pass
                
        return True
    except Exception as e:
        print(f"Error processing image {image_field.name}: {e}")
        return False
