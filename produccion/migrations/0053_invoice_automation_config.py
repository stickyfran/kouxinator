"""
Migration 0053 — Invoice Automation: fields for stats webhook.

Adds invoice_stats_* fields to ConfiguracionIntegraciones
for the WordPress invoice automation module.

The WordPress plugin creates the tables koux_kwh_records and
koux_monthly_stats directly in MySQL — no Django models needed.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('produccion', '0052_correo_auto_sync_config'),
    ]

    operations = [
        migrations.AddField(
            model_name='configuracionintegraciones',
            name='invoice_stats_url',
            field=models.CharField(
                blank=True, default='', max_length=300,
                verbose_name='Invoice Stats Webhook URL',
                help_text='URL para recibir estadísticas de facturación desde WordPress (POST con HMAC).',
            ),
        ),
        migrations.AddField(
            model_name='configuracionintegraciones',
            name='invoice_stats_api_key',
            field=models.CharField(
                blank=True, default='', max_length=200,
                verbose_name='Invoice Stats API Key',
                help_text='API Key para verificar HMAC del webhook de estadísticas.',
            ),
        ),
        migrations.AddField(
            model_name='configuracionintegraciones',
            name='invoice_stats_api_secret',
            field=models.CharField(
                blank=True, default='', max_length=200,
                verbose_name='Invoice Stats API Secret',
                help_text='API Secret para verificar HMAC del webhook de estadísticas.',
            ),
        ),
    ]
