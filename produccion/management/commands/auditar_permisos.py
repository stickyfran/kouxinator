from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable

from django.core.management.base import BaseCommand
from django.urls import URLPattern, URLResolver, get_resolver


@dataclass(frozen=True)
class UrlRow:
    pattern: str
    view_path: str
    view_name: str
    has_login_required: bool
    has_permiso_required: bool


def _iter_patterns(patterns: Iterable[object], prefix: str = "") -> Iterable[UrlRow]:
    for p in patterns:
        if isinstance(p, URLResolver):
            yield from _iter_patterns(p.url_patterns, prefix + str(p.pattern))
            continue
        if not isinstance(p, URLPattern):
            continue

        cb = p.callback
        # unwrap decorated views
        unwrapped = cb
        while hasattr(unwrapped, "__wrapped__"):
            unwrapped = unwrapped.__wrapped__  # type: ignore[attr-defined]

        mod = getattr(unwrapped, "__module__", "")
        qual = getattr(unwrapped, "__qualname__", getattr(unwrapped, "__name__", ""))
        view_path = f"{mod}.{qual}"
        view_name = getattr(p, "name", "") or ""

        # Heuristics:
        # - login_required/user_passes_test wrappers expose attributes like `login_url`
        # - permiso_required: we try to detect via wrapper chain module names (best effort)
        has_login = False
        has_perm = False

        cur: Callable = cb
        seen = set()
        while cur and id(cur) not in seen:
            seen.add(id(cur))
            m = getattr(cur, "__module__", "")
            # login_required sets `login_url` on wrapper
            if hasattr(cur, "login_url"):
                has_login = True
            if hasattr(cur, "_permiso_required"):
                has_perm = True
            cur = getattr(cur, "__wrapped__", None)  # type: ignore[assignment]

        yield UrlRow(
            pattern=prefix + str(p.pattern),
            view_path=view_path,
            view_name=view_name,
            has_login_required=has_login,
            has_permiso_required=has_perm,
        )


class Command(BaseCommand):
    help = (
        "Audita endpoints (URLs) y reporta si falta login/permisos.\n"
        "Heurístico: inspecciona la cadena de wrappers (decorators) del callback.\n"
        "\n"
        "Uso:\n"
        "  ./venv/bin/python manage.py auditar_permisos --only produccion\n"
        "  ./venv/bin/python manage.py auditar_permisos --missing-perm\n"
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--only",
            default="",
            help="Filtrar por prefijo de URL (ej: 'produccion', 'ventas', 'fiscal').",
        )
        parser.add_argument(
            "--missing-perm",
            action="store_true",
            help="Mostrar solo endpoints con login pero sin permiso_required.",
        )
        parser.add_argument(
            "--missing-login",
            action="store_true",
            help="Mostrar solo endpoints sin login_required.",
        )

    def handle(self, *args, **options):
        only = (options.get("only") or "").strip().lstrip("/")
        missing_perm = bool(options.get("missing_perm"))
        missing_login = bool(options.get("missing_login"))

        resolver = get_resolver()
        rows = list(_iter_patterns(resolver.url_patterns))

        if only:
            rows = [r for r in rows if r.pattern.lstrip("/").startswith(only)]

        if missing_perm:
            rows = [r for r in rows if r.has_login_required and not r.has_permiso_required]
        if missing_login:
            rows = [r for r in rows if not r.has_login_required]

        rows.sort(key=lambda r: (r.pattern, r.view_path))

        if not rows:
            self.stdout.write(self.style.SUCCESS("OK: no hay resultados para los filtros."))
            return

        self.stdout.write(
            f"Encontrados {len(rows)} endpoint(s). "
            f"(only='{only or '*'}', missing_perm={missing_perm}, missing_login={missing_login})"
        )
        for r in rows:
            flags = []
            flags.append("login" if r.has_login_required else "NOlogin")
            flags.append("perm" if r.has_permiso_required else "NOperm")
            name = f" name={r.view_name}" if r.view_name else ""
            self.stdout.write(f"- /{r.pattern} [{', '.join(flags)}]{name} -> {r.view_path}")

