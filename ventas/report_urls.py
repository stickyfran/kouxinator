from django.urls import path
from . import report_views

urlpatterns = [
    path('', report_views.reports_dashboard, name='reports_dashboard'),
    path('exportar/', report_views.report_export, name='report_export'),
    path('exportar/excel/', report_views.report_export_excel, name='report_export_excel'),
    path('comparacion/', report_views.report_comparacion, name='report_comparacion'),
    path('mes-detalle/', report_views.report_mes_detalle, name='report_mes_detalle'),
    path('modelo-talles/', report_views.report_modelo_talles, name='report_modelo_talles'),
]
