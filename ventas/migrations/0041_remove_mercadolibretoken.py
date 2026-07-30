"""Remove MercadoLibreToken model (OAuth now handled by WP plugin)."""
from django.db import migrations


class Migration(migrations.Migration):
    """Remove the MercadoLibreToken model that stored OAuth tokens locally.

    El OAuth de Mercado Libre ahora se maneja desde el plugin de WordPress.
    """

    dependencies = [
        ('ventas', '0040_ml_claim_status_choices'),
    ]

    operations = [
        migrations.DeleteModel(
            name='MercadoLibreToken',
        ),
    ]
