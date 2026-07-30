import os
import requests
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'kouxinator.settings')
django.setup()

from produccion.models import ConfiguracionIntegraciones
from integrations.mercadolibre_pull import MLPullConfig, _headers

cfg_db = ConfiguracionIntegraciones.get_solo()
cfg = MLPullConfig.from_db()

res = requests.get(
    f"{cfg.base_url}/items/MLA852908992",
    headers=_headers(cfg)
)
data = res.json()
print("Item MLA852908992:")
print("Listing type:", data.get('listing_type_id'))
print("Price:", data.get('price'))
print("Category:", data.get('category_id'))
