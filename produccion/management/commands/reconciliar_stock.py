from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone


class Command(BaseCommand):
    help = (
        "Audita y corrige inconsistencias seguras de stock/fechas.\n"
        "\n"
        "Correcciones seguras:\n"
        "- Unidad en STOCK sin fecha_stock -> setea fecha_stock = fecha_creacion.\n"
        "- Unidad en VENDIDO sin fecha_vendido -> setea fecha_vendido = fecha_actualizacion (fallback a now).\n"
        "\n"
        "Auditoría (solo reporte):\n"
        "- Casos probables de inconsistencia entre estado, pedido/detallepedido, depósito.\n"
        "\n"
        "Reparación especial --fix-deleted-pedidos:\n"
        "- Unidades en STOCK cuyo pedido asociado fue soft-deleted: limpia FK pedido y deposito.\n"
        "  Esto corrige el bug por el cual pedido_delete no desvinculaba las unidades del pedido,\n"
        "  dejándolas invisibles para q_stock_disponible_local().\n"
        "\n"
        "Modo por defecto: solo reporta. Usá --apply o --fix-deleted-pedidos para escribir.\n"
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--audit",
            action="store_true",
            help="Imprime un reporte de inconsistencias probables (solo lectura).",
        )
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Aplica correcciones en base de datos (por defecto es dry-run).",
        )
        parser.add_argument(
            "--apply-links",
            action="store_true",
            help=(
                "Aplica reparaciones seguras de enlaces: "
                "sincroniza UnidadFisica.pedido desde DetallePedido activo cuando falta, "
                "y normaliza depósito 'Pedidos' cuando corresponde."
            ),
        )
        parser.add_argument(
            "--fix-deleted-pedidos",
            action="store_true",
            help=(
                "Limpia FK pedido y deposito de unidades en STOCK cuyo pedido asociado "
                "fue soft-deleted. Corrige el bug de 'stock invisible' por pedido_delete. "
                "Requiere confirmación interactiva."
            ),
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=25,
            help="Máximo de IDs a listar por categoría en el reporte de auditoría.",
        )

    def handle(self, *args, **options):
        from django.db.models import Count, F, Q
        from produccion.models import Deposito, UnidadFisica
        from ventas.models import DetallePedido, Pedido

        apply = bool(options.get("apply"))
        audit = bool(options.get("audit"))
        apply_links = bool(options.get("apply_links"))
        fix_deleted_pedidos = bool(options.get("fix_deleted_pedidos"))
        limit = int(options.get("limit") or 25)

        qs_stock_sin_fecha = UnidadFisica.objects.filter(
            estado_produccion="STOCK",
            fecha_stock__isnull=True,
        )
        qs_vendido_sin_fecha = UnidadFisica.objects.filter(
            estado_produccion="VENDIDO",
            fecha_vendido__isnull=True,
        )

        n_stock = qs_stock_sin_fecha.count()
        n_vendido = qs_vendido_sin_fecha.count()

        self.stdout.write(f"STOCK sin fecha_stock: {n_stock}")
        self.stdout.write(f"VENDIDO sin fecha_vendido: {n_vendido}")

        if audit:
            self.stdout.write("")
            self.stdout.write(self.style.MIGRATE_HEADING("Auditoría de consistencias (solo reporte)"))

            # NOTA: DetallePedido is soft-deletable. "Activo" = is_deleted=False.
            detalle_activo = Q(detallepedido__isnull=False, detallepedido__is_deleted=False)
            detalle_inactivo = Q(detallepedido__isnull=True) | Q(detallepedido__is_deleted=True)

            categorias = []

            # 0) STOCK con pedido soft-deleted (bug pedido_delete)
            qs = (
                UnidadFisica.objects.filter(
                    estado_produccion="STOCK",
                    is_deleted=False,
                    pedido__isnull=False,
                    pedido__is_deleted=True,
                )
            )
            categorias.append(("STOCK con pedido soft-deleted (bug pedido_delete)", qs))

            # 1) STOCK pero con DetallePedido activo (en teoría, no debería estar disponible)
            qs = UnidadFisica.objects.filter(estado_produccion="STOCK").filter(detalle_activo)
            categorias.append(("STOCK con DetallePedido activo", qs))

            # 2) VENDIDO pero SIN DetallePedido activo (venta sin detalle activo asociado)
            #    Puede existir por ventas rápidas u otros flujos; lo marcamos como "probable" para revisar.
            qs = UnidadFisica.objects.filter(estado_produccion="VENDIDO").filter(detalle_inactivo)
            categorias.append(("VENDIDO sin DetallePedido activo", qs))

            # 3) STOCK en depósito pero sin pedido (stock inmovilizado en depósito "Pedidos" sin vínculo)
            qs = (
                UnidadFisica.objects.filter(estado_produccion="STOCK")
                .exclude(deposito__isnull=True)
                .filter(pedido__isnull=True)
            )
            categorias.append(("STOCK en depósito sin pedido asociado", qs))

            # 4) Con pedido pero estado STOCK (pedido reservado/entregado con unidad aún en STOCK)
            qs = UnidadFisica.objects.filter(pedido__isnull=False, estado_produccion="STOCK")
            categorias.append(("Con pedido asociado pero estado STOCK", qs))

            # 4b) Con pedido + STOCK pero en depósito "sospechoso"
            #     Caso válido: si el pedido es de un cliente mayorista con depósito asignado,
            #     la unidad puede estar en ese depósito.
            #     Sospechoso: depósito != "Pedidos" y depósito != pedido.cliente.deposito
            qs = (
                UnidadFisica.objects.filter(pedido__isnull=False, estado_produccion="STOCK")
                .exclude(deposito__isnull=True)
                .exclude(deposito__nombre__iexact="Pedidos")
                .exclude(deposito_id=F("pedido__cliente__deposito_id"))
            )
            categorias.append(("STOCK con pedido pero depósito sospechoso", qs))

            # 5) DetallePedido activo pero estado no esperado (ni STOCK ni VENDIDO)
            #    Señala unidades "en el limbo" dentro del pedido.
            qs = (
                UnidadFisica.objects.exclude(estado_produccion__in=["STOCK", "VENDIDO"])
                .filter(detalle_activo)
            )
            categorias.append(("DetallePedido activo pero estado != STOCK/VENDIDO", qs))

            # 6) DetallePedido activo vinculado a una Unidad sin modelo (revisar: personalizada / dato incompleto)
            qs = UnidadFisica.objects.filter(detalle_activo, modelo__isnull=True)
            categorias.append(("DetallePedido activo con Unidad sin modelo", qs))

            for titulo, qs in categorias:
                total = qs.count()
                ids = list(qs.order_by("pk").values_list("pk", flat=True)[:limit])
                suffix = "" if total <= limit else f" (mostrando {limit})"
                self.stdout.write(f"- {titulo}: {total}{suffix}")
                if ids:
                    self.stdout.write(f"  ids: {', '.join(str(i) for i in ids)}")

                # Breakdown por depósito (si aplica)
                if "depósito" in titulo.lower() and total:
                    breakdown = list(
                        qs.values("deposito__nombre")
                        .annotate(cnt=Count("id"))
                        .order_by("-cnt", "deposito__nombre")
                    )
                    if breakdown:
                        pretty = ", ".join(
                            f"{(b['deposito__nombre'] or '∅')}: {b['cnt']}" for b in breakdown
                        )
                        self.stdout.write(f"  depósitos: {pretty}")

                # Para categorías más confusas, mostrar un “snapshot” por unidad (limitado)
                if total and titulo in (
                    "STOCK en depósito sin pedido asociado",
                    "DetallePedido activo pero estado != STOCK/VENDIDO",
                    "STOCK con pedido pero depósito sospechoso",
                    "DetallePedido activo con Unidad sin modelo",
                ):
                    rows = list(
                        qs.order_by("pk")
                        .values(
                            "pk",
                            "estado_produccion",
                            "deposito__nombre",
                            "pedido_id",
                            "modelo__nombre",
                            "modelo__talle",
                            "modelo__color",
                            "notas_medidas",
                            "notas_produccion",
                        )[: min(limit, 50)]
                    )
                    for r in rows:
                        notas_bits = []
                        if r.get("notas_medidas"):
                            notas_bits.append("medidas")
                        if r.get("notas_produccion"):
                            notas_bits.append("notas")
                        notas_str = "+".join(notas_bits) if notas_bits else "∅"
                        self.stdout.write(
                            "  - "
                            f"#{r['pk']} {r['estado_produccion']} | "
                            f"dep={r['deposito__nombre'] or '∅'} | "
                            f"pedido={r['pedido_id'] or '∅'} | "
                            f"{(r['modelo__nombre'] or '∅')} {r['modelo__talle'] or ''} {r['modelo__color'] or ''} | "
                            f"notas={notas_str}".strip()
                        )

            self.stdout.write("")
            self.stdout.write(self.style.WARNING("Fin auditoría. No se aplicaron cambios."))

        if fix_deleted_pedidos:
            # ── Reparación: limpiar pedido/deposito de unidades cuyo pedido fue soft-deleted ──
            qs_afectadas = UnidadFisica.objects.filter(
                estado_produccion="STOCK",
                is_deleted=False,
                pedido__isnull=False,
                pedido__is_deleted=True,
            ).select_related("modelo", "pedido")

            total_afectadas = qs_afectadas.count()
            if total_afectadas == 0:
                self.stdout.write(self.style.SUCCESS("No hay unidades con pedido soft-deleted para reparar."))
            else:
                # Mostrar preview
                self.stdout.write("")
                self.stdout.write(
                    self.style.WARNING(
                        f"Se limpiarán los FK pedido y deposito de {total_afectadas} unidad(es):"
                    )
                )
                for u in qs_afectadas.order_by("pedido_id", "pk"):
                    modelo_str = (
                        f"{u.modelo.nombre} {u.modelo.color} {u.modelo.talle}"
                        if u.modelo
                        else "∅"
                    )
                    self.stdout.write(
                        f"  Unidad #{u.pk:<6} | {modelo_str:<35} | "
                        f"Pedido #{u.pedido_id:<5} (soft-deleted) | "
                        f"Deposito: {u.deposito.nombre if u.deposito else 'none'}"
                    )

                # Confirmación interactiva
                confirm = input(
                    "\n¿Aplicar reparación? (escribe 'reparar' para confirmar): "
                )
                if confirm.strip().lower() != "reparar":
                    self.stdout.write(self.style.WARNING("Reparación cancelada."))
                else:
                    # Hacer backup de los IDs antes de modificar
                    ids_afectadas = list(qs_afectadas.values_list("pk", flat=True))
                    with transaction.atomic():
                        fixed = UnidadFisica.objects.filter(pk__in=ids_afectadas).update(
                            pedido=None,
                            deposito=None,
                        )
                    self.stdout.write(
                        self.style.SUCCESS(
                            f"Reparacion completada: {fixed} unidad(es) reincorporadas al stock disponible."
                        )
                    )
            # Si solo se pidió --fix-deleted-pedidos, no seguir con dry-run ni apply
            if not apply and not apply_links:
                return

        if not apply and not apply_links:
            self.stdout.write(self.style.WARNING("Dry-run. Usá --apply para aplicar cambios."))
            return

        with transaction.atomic():
            fixed_links = 0
            fixed_deposito_pedidos = 0
            cleared_deposito_pedidos = 0

            if apply_links:
                # 1) Si una Unidad tiene DetallePedido activo pero no tiene Unidad.pedido,
                #    sincronizar el FK para reflejar el pedido asociado.
                detalles = (
                    DetallePedido.objects.filter(is_deleted=False, unidad_fisica__isnull=False)
                    .select_related("pedido", "unidad_fisica")
                    .only("pk", "pedido_id", "unidad_fisica_id")
                )
                for d in detalles:
                    u = d.unidad_fisica
                    if not u:
                        continue
                    if u.pedido_id is None and d.pedido_id is not None:
                        UnidadFisica.objects.filter(pk=u.pk, pedido__isnull=True).update(pedido_id=d.pedido_id)
                        fixed_links += 1

                # 2) Si una unidad está en STOCK y tiene pedido asociado, garantizar depósito "Pedidos"
                #    (si no tiene uno ya). Esto replica la intención de `avanzar_estado`.
                deposito_pedidos, _ = Deposito.objects.get_or_create(
                    nombre="Pedidos",
                    defaults={"descripcion": "Depósito automático para unidades de pedidos de producción"},
                )
                qs_stock_con_pedido_sin_deposito = UnidadFisica.objects.filter(
                    estado_produccion="STOCK",
                    pedido__isnull=False,
                    deposito__isnull=True,
                    is_deleted=False,
                )
                fixed_deposito_pedidos = qs_stock_con_pedido_sin_deposito.update(deposito=deposito_pedidos)

                # 3) Si una unidad quedó en depósito "Pedidos" pero NO tiene pedido ni DetallePedido activo,
                #    es casi seguro que está mal “reservada”: limpiar depósito.
                qs_deposito_pedidos_huerfanas = (
                    UnidadFisica.objects.filter(
                        deposito=deposito_pedidos,
                        pedido__isnull=True,
                        is_deleted=False,
                    )
                    .filter(Q(detallepedido__isnull=True) | Q(detallepedido__is_deleted=True))
                )
                cleared_deposito_pedidos = qs_deposito_pedidos_huerfanas.update(deposito=None)

            fixed_stock = 0
            for u in qs_stock_sin_fecha.select_for_update().only("pk", "fecha_creacion"):
                u.fecha_stock = u.fecha_creacion or timezone.now()
                u.save(update_fields=["fecha_stock"])
                fixed_stock += 1

            fixed_vendido = 0
            for u in qs_vendido_sin_fecha.select_for_update().only("pk", "fecha_actualizacion"):
                u.fecha_vendido = u.fecha_actualizacion or timezone.now()
                u.save(update_fields=["fecha_vendido"])
                fixed_vendido += 1

        self.stdout.write(self.style.SUCCESS(f"Corregidas STOCK sin fecha_stock: {fixed_stock}"))
        self.stdout.write(self.style.SUCCESS(f"Corregidas VENDIDO sin fecha_vendido: {fixed_vendido}"))
        if apply_links:
            self.stdout.write(self.style.SUCCESS(f"Sincronizados links Unidad→Pedido: {fixed_links}"))
            self.stdout.write(self.style.SUCCESS(f"Asignado depósito 'Pedidos' (STOCK con pedido): {fixed_deposito_pedidos}"))
            self.stdout.write(self.style.SUCCESS(f"Limpieza depósito 'Pedidos' huérfanas: {cleared_deposito_pedidos}"))

