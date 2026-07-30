"""
Diagnostico: unidades fisicas 'perdidas' por bug en pedido_delete.

El bug: al eliminar un pedido (pedido_delete), se restaura estado_produccion='STOCK'
pero NO se limpian los FK `pedido` y `deposito` de la UnidadFisica.
Como q_stock_disponible_local() exige pedido__isnull=True y deposito__isnull=True,
la unidad queda invisible para consultas de stock, aunque esta en STOCK.

Este comando reporta:
  - Unidades en STOCK con pedido FK apuntando a un pedido soft-deleted
  - Unidades en STOCK con deposito, desglosadas por modelo/color/talle
  - El detalle de cada pedido borrado que dejo unidades huerfanas

Uso: py manage.py diagnosticar_stock_huerfano [--reporte-completo]
"""

from django.core.management.base import BaseCommand
from django.db.models import Count, Q


class Command(BaseCommand):
    help = "Diagnostica unidades 'perdidas' del stock por bug en pedido_delete."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reporte-completo",
            action="store_true",
            help="Muestra todas las unidades individuales (no solo el resumen agrupado).",
        )

    def handle(self, *args, **options):
        from produccion.models import UnidadFisica
        from ventas.models import Pedido

        mostrar_detalle = options.get("reporte_completo", False)

        self.stdout.write("=" * 60)
        self.stdout.write("DIAGNOSTICO DE STOCK HUERFANO")
        self.stdout.write("=" * 60)
        self.stdout.write("")

        # -- Categoria A: STOCK con pedido FK -> pedido soft-deleted --
        self.stdout.write("A) Unidades en STOCK con pedido soft-deleted")
        self.stdout.write(
            "   Estas unidades son las claramente 'perdidas' por el bug: "
            "el pedido fue eliminado pero el FK no se limpio."
        )

        qs_con_pedido_borrado = UnidadFisica.objects.filter(
            estado_produccion="STOCK",
            is_deleted=False,
            pedido__isnull=False,
            pedido__is_deleted=True,
        ).select_related("modelo", "pedido", "deposito")

        total_a = qs_con_pedido_borrado.count()
        self.stdout.write(f"   Total: {total_a} unidades\n")

        # Agrupar por modelo + pedido
        if total_a:
            # Breakdown por modelo
            por_modelo = (
                qs_con_pedido_borrado.values(
                    "modelo__nombre", "modelo__color", "modelo__talle"
                )
                .annotate(cnt=Count("id"))
                .order_by("-cnt", "modelo__nombre", "modelo__color", "modelo__talle")
            )
            self.stdout.write("   -- Por Modelo / Color / Talle --")
            self.stdout.write(
                f"   {'Modelo':<25} {'Color':<15} {'Talle':<8} {'Cant':<6}"
            )
            self.stdout.write("   " + "-" * 60)
            for row in por_modelo:
                self.stdout.write(
                    f"   {row['modelo__nombre'] or '?':<25} "
                    f"{row['modelo__color'] or '?':<15} "
                    f"{row['modelo__talle'] or '?':<8} "
                    f"{row['cnt']:<6}"
                )

            # Breakdown por pedido origen
            self.stdout.write("")
            self.stdout.write("   -- Por Pedido Origen --")
            por_pedido = (
                qs_con_pedido_borrado.values("pedido__pk", "pedido__fecha_creacion")
                .annotate(cnt=Count("id"))
                .order_by("-cnt")
            )
            for row in por_pedido:
                self.stdout.write(
                    f"   Pedido #{row['pedido__pk']} "
                    f"(creado {row['pedido__fecha_creacion'].strftime('%Y-%m-%d') if row['pedido__fecha_creacion'] else '?'}) "
                    f"-> {row['cnt']} unidad(es)"
                )

            if mostrar_detalle:
                self.stdout.write("")
                self.stdout.write("   -- Detalle individual --")
                for u in qs_con_pedido_borrado.order_by("pedido_id", "pk")[:200]:
                    modelo_str = (
                        f"{u.modelo.nombre} {u.modelo.color} {u.modelo.talle}"
                        if u.modelo
                        else "?"
                    )
                    deposito_str = u.deposito.nombre if u.deposito else "?"
                    self.stdout.write(
                        f"   Unidad #{u.pk:<6} | "
                        f"{modelo_str:<35} | "
                        f"Pedido #{u.pedido_id:<5} | "
                        f"Deposito: {deposito_str}"
                    )
        else:
            self.stdout.write(self.style.SUCCESS("   [OK] No hay unidades en esta categoria."))

        # -- Categoria B: STOCK con deposito (sin pedido borrado) --
        self.stdout.write("")
        self.stdout.write("B) Unidades en STOCK con deposito (pedido no borrado o sin pedido)")
        self.stdout.write(
            "   Estas unidades pueden estar legitimamente en un deposito (mayorista), "
            "o pueden ser tambien 'perdidas' si la reserva quedo colgada."
        )

        qs_con_deposito = UnidadFisica.objects.filter(
            estado_produccion="STOCK",
            is_deleted=False,
            deposito__isnull=False,
        ).select_related("modelo", "pedido", "deposito")

        total_b = qs_con_deposito.count()
        self.stdout.write(f"   Total: {total_b} unidades\n")

        if total_b:
            # Por deposito
            por_deposito = (
                qs_con_deposito.values("deposito__nombre")
                .annotate(cnt=Count("id"))
                .order_by("-cnt")
            )
            self.stdout.write("   -- Por Deposito --")
            for row in por_deposito:
                self.stdout.write(f"   {row['deposito__nombre'] or '?'}: {row['cnt']}")

            # Por modelo
            self.stdout.write("")
            self.stdout.write("   -- Por Modelo / Color / Talle --")
            por_modelo_b = (
                qs_con_deposito.values(
                    "modelo__nombre", "modelo__color", "modelo__talle"
                )
                .annotate(cnt=Count("id"))
                .order_by("-cnt", "modelo__nombre", "modelo__color", "modelo__talle")
            )
            self.stdout.write(
                f"   {'Modelo':<25} {'Color':<15} {'Talle':<8} {'Cant':<6}"
            )
            self.stdout.write("   " + "-" * 60)
            for row in por_modelo_b:
                self.stdout.write(
                    f"   {row['modelo__nombre'] or '?':<25} "
                    f"{row['modelo__color'] or '?':<15} "
                    f"{row['modelo__talle'] or '?':<8} "
                    f"{row['cnt']:<6}"
                )

            if mostrar_detalle:
                self.stdout.write("")
                self.stdout.write("   -- Detalle individual --")
                for u in qs_con_deposito.order_by("deposito__nombre", "pk")[:200]:
                    modelo_str = (
                        f"{u.modelo.nombre} {u.modelo.color} {u.modelo.talle}"
                        if u.modelo
                        else "?"
                    )
                    pedido_str = f"#{u.pedido_id}" if u.pedido_id else "?"
                    self.stdout.write(
                        f"   Unidad #{u.pk:<6} | "
                        f"{modelo_str:<35} | "
                        f"Pedido: {pedido_str:<6} | "
                        f"Deposito: {u.deposito.nombre}"
                    )
        else:
            self.stdout.write(self.style.SUCCESS("   [OK] No hay unidades en esta categoria."))

        # -- Resumen final --
        self.stdout.write("")
        self.stdout.write("=" * 60)
        self.stdout.write("RESUMEN")
        self.stdout.write(f"   Categoria A (pedido borrado, FK sin limpiar): {total_a}")
        self.stdout.write(f"   Categoria B (en deposito):                   {total_b}")
        self.stdout.write(f"   Total unidades 'potencialmente perdidas':    {total_a + total_b}")
        self.stdout.write("")
        self.stdout.write(
            self.style.WARNING(
                "Las unidades de categoria A son las que el bug afecto directamente. "
                "Al ejecutar la reparacion con --fix-deleted-pedidos en reconcile_stock, "
                "se limpian los FK y las unidades vuelven al stock visible."
            )
        )
