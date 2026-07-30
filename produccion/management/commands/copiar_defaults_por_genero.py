from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from produccion.models import Modelo, ModeloInsumo


class Command(BaseCommand):
    help = (
        "Copia insumos + talleres/costos desde un modelo base a todos los modelos "
        "de un género. Por defecto: Ramones -> Masculino, Ramona -> Femenino."
    )

    def add_arguments(self, parser):
        parser.add_argument("--base-m", default="Ramones", help="Nombre del modelo base Masculino.")
        parser.add_argument("--base-f", default="Ramona", help="Nombre del modelo base Femenino.")
        parser.add_argument("--dry-run", action="store_true", help="No escribe en DB, solo muestra qué haría.")
        parser.add_argument(
            "--include-bases",
            action="store_true",
            help="También aplica a los modelos base (por defecto se excluyen).",
        )

    def _get_base(self, nombre, genero):
        base = (
            Modelo.objects.filter(nombre=nombre, genero=genero)
            .select_related("taller_corte", "taller_confeccion")
            .first()
        )
        if not base:
            raise CommandError(f'No encontré modelo base "{nombre}" con género "{genero}".')
        return base

    def _apply(self, base, targets, dry_run=False):
        src_insumos = list(
            ModeloInsumo.objects.filter(modelo=base).values_list("insumo_id", "cantidad")
        )

        self.stdout.write(
            self.style.MIGRATE_HEADING(
                f'Base: "{base.nombre}" ({base.get_genero_display()})  —  targets: {targets.count()}'
            )
        )
        self.stdout.write(
            f"- Taller corte: {base.taller_corte or '—'} | costo: {base.costo_corte if base.costo_corte is not None else 'auto'}"
        )
        self.stdout.write(
            f"- Taller confección: {base.taller_confeccion or '—'} | costo: {base.costo_confeccion if base.costo_confeccion is not None else 'auto'}"
        )
        self.stdout.write(f"- Insumos a copiar: {len(src_insumos)}")

        if dry_run:
            return

        # Update talleres/costos en masa
        targets.update(
            taller_corte=base.taller_corte,
            taller_confeccion=base.taller_confeccion,
            costo_corte=base.costo_corte,
            costo_confeccion=base.costo_confeccion,
        )

        # Reemplazar insumos por modelo (delete + bulk_create)
        target_ids = list(targets.values_list("pk", flat=True))
        for pk in target_ids:
            ModeloInsumo.objects.filter(modelo_id=pk).delete()
            if src_insumos:
                ModeloInsumo.objects.bulk_create(
                    [
                        ModeloInsumo(modelo_id=pk, insumo_id=ins_id, cantidad=cant)
                        for ins_id, cant in src_insumos
                    ]
                )

    @transaction.atomic
    def handle(self, *args, **options):
        base_m = self._get_base(options["base_m"], "M")
        base_f = self._get_base(options["base_f"], "F")
        dry_run = bool(options["dry_run"])
        include_bases = bool(options["include_bases"])

        targets_m = Modelo.objects.filter(genero="M")
        targets_f = Modelo.objects.filter(genero="F")
        if not include_bases:
            targets_m = targets_m.exclude(nombre=base_m.nombre)
            targets_f = targets_f.exclude(nombre=base_f.nombre)

        self._apply(base_m, targets_m, dry_run=dry_run)
        self._apply(base_f, targets_f, dry_run=dry_run)

        if dry_run:
            self.stdout.write(self.style.WARNING("DRY RUN: no se escribió nada en la DB."))
        else:
            self.stdout.write(self.style.SUCCESS("Listo: defaults copiados por género."))

