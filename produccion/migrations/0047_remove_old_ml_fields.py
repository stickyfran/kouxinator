"""Remove old MercadoLibre OAuth fields from ConfiguracionIntegraciones.

El OAuth de Mercado Libre ahora se maneja desde el plugin de WordPress,
por lo que los campos ml_app_id, ml_client_secret, ml_redirect_uri,
ml_site_id y ml_timeout_s ya no son necesarios.
"""
from django.db import migrations, models


class Migration(migrations.Migration):
    """Remove old ML OAuth fields from ConfiguracionIntegraciones."""

    dependencies = [
        ('produccion', '0046_ml_pull_config'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='configuracionintegraciones',
            name='ml_app_id',
        ),
        migrations.RemoveField(
            model_name='configuracionintegraciones',
            name='ml_client_secret',
        ),
        migrations.RemoveField(
            model_name='configuracionintegraciones',
            name='ml_redirect_uri',
        ),
        migrations.RemoveField(
            model_name='configuracionintegraciones',
            name='ml_site_id',
        ),
        migrations.RemoveField(
            model_name='configuracionintegraciones',
            name='ml_timeout_s',
        ),
    ]
