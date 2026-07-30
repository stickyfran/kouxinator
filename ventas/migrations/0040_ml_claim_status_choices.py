# Generated migration: add choices to MLOrderClaim.status for get_status_display support.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('ventas', '0039_ml_pending_item'),
    ]

    operations = [
        migrations.AlterField(
            model_name='mlorderclaim',
            name='status',
            field=models.CharField(
                blank=True,
                choices=[
                    ('open', 'Abierto'),
                    ('under_review', 'En revisión'),
                    ('resolved', 'Resuelto'),
                    ('closed', 'Cerrado'),
                ],
                default='open',
                help_text='Estado del reclamo.',
                max_length=20,
                verbose_name='Estado',
            ),
        ),
    ]
