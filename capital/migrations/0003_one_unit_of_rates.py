from decimal import Decimal

import django.utils.timezone
from django.db import migrations, models


def turn_rates_over(apps, schema_editor):
    """Every rate becomes dollars for one unit of the asset."""
    Asset = apps.get_model('capital', 'Asset')
    Rate = apps.get_model('capital', 'Rate')
    for asset in Asset.objects.filter(inverted=True):
        asset.show_reversed = not asset.show_reversed
        asset.save()
        for rate in Rate.objects.filter(asset=asset):
            rate.value = Decimal(1) / rate.value
            rate.save()


class Migration(migrations.Migration):

    dependencies = [
        ('capital', '0002_asset_show_reversed'),
    ]

    operations = [
        # the way back needs nothing: such rates are right with inverted=False
        migrations.RunPython(turn_rates_over, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name='asset',
            name='inverted',
        ),
        migrations.AddField(
            model_name='snapshot',
            name='saved_at',
            field=models.DateTimeField(auto_now=True, default=django.utils.timezone.now, verbose_name='Сохранено'),
            preserve_default=False,
        ),
    ]
