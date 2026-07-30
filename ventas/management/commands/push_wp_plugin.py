"""Management command: Push WordPress plugin update from Django.

Packages the local plugin files (wp_plugins/koux-flexible-woocommerce-price-sync/)
into a ZIP and sends them to the WordPress site's self-update endpoint,
without needing to enter the WordPress admin panel.

Uso:
    python manage.py push_wp_plugin
    python manage.py push_wp_plugin --dry-run
    python manage.py push_wp_plugin --url https://ejemplo.com/wp-json/koux-sync/v1/plugin-update
    python manage.py push_wp_plugin --verbose
"""

from __future__ import annotations

import logging
from argparse import ArgumentParser

from django.core.management.base import BaseCommand, CommandError

from integrations.plugin_push import (
    PLUGIN_SOURCE_DIR,
    PluginPushConfig,
    PluginPushError,
    push_plugin_update,
)

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Empaqueta y envía el plugin de WordPress desde Django, sin entrar al panel WP."

    def add_arguments(self, parser: ArgumentParser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Solo mostrar qué se enviaría, sin hacer la petición HTTP.",
        )
        parser.add_argument(
            "--url",
            type=str,
            default=None,
            help=(
                "URL del endpoint plugin-update en WordPress. "
                "Si no se especifica, se lee desde la DB (ConfiguracionIntegraciones)."
            ),
        )
        parser.add_argument(
            "--verbose",
            action="store_true",
            help="Mostrar salida detallada (DEBUG level).",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        verbose = options["verbose"]
        override_url = options["url"]

        log_level = logging.DEBUG if verbose else logging.INFO
        logging.basicConfig(
            level=log_level,
            format="%(message)s",
        )

        # ── Validate plugin source exists ──
        if not PLUGIN_SOURCE_DIR.is_dir():
            raise CommandError(
                f"No se encontró el directorio del plugin:\n"
                f"  {PLUGIN_SOURCE_DIR}\n\n"
                f"Asegurate de ejecutar este comando desde el proyecto Django "
                f"que contiene la carpeta wp_plugins/."
            )

        self.stdout.write(self.style.NOTICE(f"[Plugin source] {PLUGIN_SOURCE_DIR}"))

        # ── Load config ──
        try:
            if override_url:
                # Use the override URL but read credentials from DB
                from produccion.models import ConfiguracionIntegraciones

                db_cfg = ConfiguracionIntegraciones.get_solo()
                api_key = (db_cfg.woo_push_api_key or "").strip()
                api_secret = (db_cfg.woo_push_api_secret or "").strip()

                if not api_key or not api_secret:
                    # Try env
                    import os as os_mod
                    api_key = api_key or (os_mod.getenv("PLUGIN_PUSH_API_KEY") or "").strip()
                    api_secret = api_secret or (os_mod.getenv("PLUGIN_PUSH_API_SECRET") or "").strip()

                if not api_key or not api_secret:
                    raise PluginPushError(
                        "No se encontraron credenciales API. "
                        "Usá PLUGIN_PUSH_API_KEY / PLUGIN_PUSH_API_SECRET "
                        "en .env, o configurá WOO_PUSH_API_KEY / WOO_PUSH_API_SECRET "
                        "en Admin → Producción → Configuración de Integraciones."
                    )

                cfg_config = PluginPushConfig(
                    url=override_url,
                    api_key=api_key,
                    api_secret=api_secret,
                    timeout_s=60,
                )
            else:
                cfg_config = PluginPushConfig.from_db()

        except PluginPushError as e:
            raise CommandError(str(e))

        self.stdout.write(self.style.NOTICE(f"[WordPress endpoint] {cfg_config.url}"))

        if dry_run:
            self.stdout.write(self.style.WARNING("[DRY RUN] No se enviara nada."))

        # ── Push ──
        try:
            result = push_plugin_update(cfg_config, dry_run=dry_run)
        except PluginPushError as e:
            raise CommandError(str(e))

        if dry_run:
            self.stdout.write(self.style.SUCCESS(
                f"[DRY RUN OK] Listo para enviar:\n"
                f"   Version: {result['version']}\n"
                f"   Tamano: {result['size_kb']} KB\n"
                f"   URL: {result['url']}"
            ))
        else:
            version = result.get("version", "?")
            backup = result.get("backup_path", "N/A")
            message = result.get("message", "")

            self.stdout.write(self.style.SUCCESS(
                f"[OK] Plugin actualizado correctamente.\n"
                f"   Version instalada: {version}\n"
                f"   Backup en: {backup}\n"
                f"   Mensaje: {message}"
            ))

            self.stdout.write(self.style.NOTICE(
                "\n[Nota] WordPress puede necesitar unos segundos "
                "para refrescar la cache de plugins."
            ))
