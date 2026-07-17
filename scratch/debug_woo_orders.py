import os
import django
import sys

# Setup Django
sys.path.append('C:\\Users\\Franco\\Documents\\Programando\\kouxflexible\\kouxinator')
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'koux_flexible.settings')
django.setup()

from produccion.models import Modelo
from integrations.woocommerce import WooConfig, list_orders

cfg = WooConfig.from_db()
print("Fetching last 100 orders...")
orders, hdr = list_orders(cfg, page=1, per_page=100, order='desc', orderby='date')
print(f"Fetched {len(orders)} orders.")

mapped_skus = set(Modelo.objects.exclude(woocommerce_sku='').values_list('woocommerce_sku', flat=True))
mapped_product_ids = set(Modelo.objects.filter(woocommerce_product_id__isnull=False).values_list('woocommerce_product_id', flat=True))

print(f"Mapped SKUs in DB: {len(mapped_skus)}")
print(f"Mapped Product IDs in DB: {len(mapped_product_ids)}")

print("\nScanning order line items:")
unmapped_found = 0
for o in orders:
    for line in o.get('line_items') or []:
        sku = (line.get('sku') or '').strip()
        product_id = line.get('product_id')
        name = line.get('name')
        
        try:
            p_id = int(product_id) if product_id else None
        except:
            p_id = None
            
        is_mapped = False
        if sku and sku in mapped_skus:
            is_mapped = True
        if p_id and p_id in mapped_product_ids:
            is_mapped = True
            
        if not is_mapped:
            print(f"[UNMAPPED] Order {o.get('id')} - Item: '{name}' | SKU: '{sku}' | Product ID: {product_id}")
            unmapped_found += 1
        else:
            print(f"[MAPPED] Order {o.get('id')} - Item: '{name}' | SKU: '{sku}' | Product ID: {product_id}")

print(f"\nTotal unmapped line items found in last 100 orders: {unmapped_found}")
