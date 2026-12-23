from django.contrib import admin

from capital.models import Asset, Holding, Rate, Snapshot


class HoldingInline(admin.TabularInline):
    model = Holding
    extra = 0


class RateInline(admin.TabularInline):
    model = Rate
    extra = 0


@admin.register(Asset)
class AssetAdmin(admin.ModelAdmin):
    list_display = ['name', 'symbol', 'user', 'inverted', 'show_reversed',
                    'volatile']
    list_filter = ['user', 'volatile']


@admin.register(Snapshot)
class SnapshotAdmin(admin.ModelAdmin):
    list_display = ['date', 'user']
    list_filter = ['user']
    inlines = [HoldingInline, RateInline]
