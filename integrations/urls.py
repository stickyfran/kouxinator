"""
integrations/urls.py — URLs for external integration webhooks.
"""

from django.urls import path

from integrations.views import webhook_invoice_stats

app_name = 'integrations'

urlpatterns = [
    path(
        'webhooks/invoice-stats/',
        webhook_invoice_stats,
        name='webhook_invoice_stats',
    ),
]
