"""Add indexes for audit list filtering fields."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("auditoria", "0001_initial"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="registroauditoria",
            index=models.Index(
                fields=["accion"],
                name="idx_audit_accion",
            ),
        ),
        migrations.AddIndex(
            model_name="registroauditoria",
            index=models.Index(
                fields=["modelo"],
                name="idx_audit_modelo",
            ),
        ),
    ]
