"""
Script de limpieza de base de datos para pasar a producción.

MANTIENE:
  - CanalVenta (canales de venta configurados)
  - EstadoPedido (estados del pipeline)
  - Usuarios de Django (auth_user)
  - Grupos de Django (auth_group / roles)

ELIMINA:
  - Todos los Pedidos, Clientes, DetallePedidos, MovimientoEnvios
  - Todos los Talleres, Modelos, UnidadFisicas, Insumos
  - TipoCambio, CostoTramoEnvio, PagoTaller, ModeloInsumo
  - HistorialPrecioInsumo
  - Notificaciones, ConfiguracionAlerta
  - RegistroAuditoria
  - Todo el historial de django-simple-history

USO:
  python manage.py shell < reset_db_produccion.py

ADVERTENCIA: Esta operación es IRREVERSIBLE. Hacé un backup de db.sqlite3 antes.
"""

print("=" * 60)
print("RESET DE BASE DE DATOS — PREPARACIÓN PARA PRODUCCIÓN")
print("=" * 60)
print()

from produccion.models import (
    Taller, Modelo, UnidadFisica, Insumo,
    TipoCambio, ModeloInsumo, HistorialPrecioInsumo, PagoTaller
)
from ventas.models import (
    Cliente, Pedido, DetallePedido,
    MovimientoEnvio, CostoTramoEnvio,
    CanalVenta, EstadoPedido
)
from notificaciones.models import Notificacion, ConfiguracionAlerta
from auditoria.models import RegistroAuditoria


# ──────────────────────────────────────────────────────────────
# 1. VENTAS — borrar en orden por FK
# ──────────────────────────────────────────────────────────────
print("Borrando MovimientoEnvio...", end=" ")
n, _ = MovimientoEnvio.objects.all().delete()
print(f"{n} registros eliminados")

print("Borrando CostoTramoEnvio...", end=" ")
n, _ = CostoTramoEnvio.objects.all().delete()
print(f"{n} registros eliminados")

print("Borrando DetallePedido (incluye soft-deleted)...", end=" ")
n, _ = DetallePedido.all_objects.all().delete()
print(f"{n} registros eliminados")

print("Borrando Pedido (incluye soft-deleted)...", end=" ")
n, _ = Pedido.all_objects.all().delete()
print(f"{n} registros eliminados")

print("Borrando Cliente (incluye soft-deleted)...", end=" ")
n, _ = Cliente.all_objects.all().delete()
print(f"{n} registros eliminados")

# ──────────────────────────────────────────────────────────────
# 2. PRODUCCIÓN — borrar en orden por FK
# ──────────────────────────────────────────────────────────────
print()
print("Borrando PagoTaller...", end=" ")
n, _ = PagoTaller.objects.all().delete()
print(f"{n} registros eliminados")

print("Borrando UnidadFisica (incluye soft-deleted)...", end=" ")
n, _ = UnidadFisica.all_objects.all().delete()
print(f"{n} registros eliminados")

print("Borrando ModeloInsumo...", end=" ")
n, _ = ModeloInsumo.objects.all().delete()
print(f"{n} registros eliminados")

print("Borrando Modelo (incluye soft-deleted)...", end=" ")
n, _ = Modelo.all_objects.all().delete()
print(f"{n} registros eliminados")

print("Borrando HistorialPrecioInsumo...", end=" ")
n, _ = HistorialPrecioInsumo.objects.all().delete()
print(f"{n} registros eliminados")

print("Borrando Insumo (incluye soft-deleted)...", end=" ")
n, _ = Insumo.all_objects.all().delete()
print(f"{n} registros eliminados")

print("Borrando Taller (incluye soft-deleted)...", end=" ")
n, _ = Taller.all_objects.all().delete()
print(f"{n} registros eliminados")

print("Borrando TipoCambio...", end=" ")
n, _ = TipoCambio.objects.all().delete()
print(f"{n} registros eliminados")

# ──────────────────────────────────────────────────────────────
# 3. NOTIFICACIONES Y AUDITORÍA
# ──────────────────────────────────────────────────────────────
print()
print("Borrando Notificacion...", end=" ")
n, _ = Notificacion.objects.all().delete()
print(f"{n} registros eliminados")

print("Borrando ConfiguracionAlerta...", end=" ")
n, _ = ConfiguracionAlerta.objects.all().delete()
print(f"{n} registros eliminados")

print("Borrando RegistroAuditoria...", end=" ")
n, _ = RegistroAuditoria.objects.all().delete()
print(f"{n} registros eliminados")

# ──────────────────────────────────────────────────────────────
# 4. HISTORIAL (django-simple-history)
# ──────────────────────────────────────────────────────────────
print()
print("Borrando historial de cambios (simple-history)...")

for model, label in [
    (Taller,          "Taller"),
    (Insumo,          "Insumo"),
    (Modelo,          "Modelo"),
    (UnidadFisica,    "UnidadFisica"),
    (TipoCambio,      "TipoCambio"),
    (Cliente,         "Cliente"),
    (CanalVenta,      "CanalVenta"),
    (EstadoPedido,    "EstadoPedido"),
    (Pedido,          "Pedido"),
    (DetallePedido,   "DetallePedido"),
]:
    try:
        n, _ = model.history.all().delete()
        print(f"  Historial {label}: {n} registros eliminados")
    except AttributeError:
        pass  # modelo sin historial

# ──────────────────────────────────────────────────────────────
# 5. VERIFICACIÓN FINAL
# ──────────────────────────────────────────────────────────────
print()
print("=" * 60)
print("VERIFICACIÓN FINAL — datos conservados:")
print(f"  CanalVenta:   {CanalVenta.all_objects.count()} registros")
print(f"  EstadoPedido: {EstadoPedido.all_objects.count()} registros")

from django.contrib.auth.models import User, Group
print(f"  Usuarios:     {User.objects.count()} registros")
print(f"  Grupos:       {Group.objects.count()} registros")
print()
print("LIMPIEZA COMPLETADA. La base de datos está lista para producción.")
print("=" * 60)
