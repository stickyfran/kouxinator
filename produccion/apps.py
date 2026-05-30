from django.apps import AppConfig


class ProduccionConfig(AppConfig):
    name = 'produccion'

    def ready(self):
        import produccion.signals  # noqa: F401
