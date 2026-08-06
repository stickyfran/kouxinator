"""
ventas/management/commands/push_wp_theme.py — CLI tool for theme push.

Usage:
    python manage.py push_wp_theme
    python manage.py push_wp_theme --dry-run
    python manage.py push_wp_theme --url https://ejemplo.com/wp-json/koux-sync/v1/theme-update --api-key KEY --api-secret SECRET
"""

import sys
from django.core.management.base import BaseCommand
from integrations.theme_push import (
    ThemePushConfig,
    ThemePushError,
    push_theme_update,
)


class Command(BaseCommand):
    help = "Empaqueta y envía el tema Prontera a la API de WordPress para su actualización."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Genera el ZIP y simula el envío sin hacer peticiones HTTP.",
        )
        parser.add_argument(
            "--url",
            type=str,
            default="",
            help="URL del endpoint theme-update (default: derivado de DB o env).",
        )
        parser.add_argument(
            "--api-key",
            type=str,
            default="",
            help="API Key (default: DB o env).",
        )
        parser.add_argument(
            "--api-secret",
            type=str,
            default="",
            help="API Secret (default: DB o env).",
        )

    def handle(self, *args, **options):
        dry_run = bool(options.get("dry_run"))
        url = (options.get("url") or "").strip()
        api_key = (options.get("api_key") or "").strip()
        api_secret = (options.get("api_secret") or "").strip()

        if url or api_key or api_secret:
            if not url or not api_key or not api_secret:
                self.stderr.write(
                    self.style.ERROR(
                        "Si especificás --url, --api-key o --api-secret, debés proveer las tres."
                    )
                )
                sys.exit(1)
            cfg = ThemePushConfig(
                url=url,
                api_key=api_key,
                api_secret=api_secret,
            )
        else:
            try:
                cfg = ThemePushConfig.from_db()
            except ThemePushError as e:
                self.stderr.write(self.style.ERROR(str(e)))
                sys.exit(1)

        self.stdout.write(
            self.style.MIGRATE_HEADING(
                f"Preparando actualización del tema Prontera para {cfg.url} ..."
            )
        )

        try:
            result = push_theme_update(cfg, dry_run=dry_run)
        except ThemePushError as e:
            self.stderr.write(self.style.ERROR(f"Error: {e}"))
            sys.exit(1)

        if result.get("dry_run"):
            self.stdout.write(
                self.style.SUCCESS(
                    f"[DRY RUN OK] Tema versión {result['version']} ({result['size_kb']} KB) listo para {result['url']}"
                )
            )
        else:
            self.stdout.write(
                self.style.SUCCESS(
                    f"✔ Tema Prontera actualizado exitosamente en WordPress.\n"
                    f"  - Versión instalada: {result.get('version', '?')}\n"
                    f"  - Backup anterior: {result.get('backup_path', 'N/A')}"
                )
            )
