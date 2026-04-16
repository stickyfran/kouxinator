"""Add composite index (usuario, leida) for context processor query + tipo index."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("notificaciones", "0001_initial"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="notificacion",
            index=models.Index(
                fields=["usuario", "leida"],
                name="idx_notif_usuario_leida",
            ),
        ),
        migrations.AddIndex(
            model_name="notificacion",
            index=models.Index(
                fields=["tipo"],
                name="idx_notif_tipo",
            ),
        ),
    ]
