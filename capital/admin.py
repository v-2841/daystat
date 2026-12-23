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
    list_filter = ['user', 'volatile', 'show_reversed', 'inverted']


@admin.register(Snapshot)
class SnapshotAdmin(admin.ModelAdmin):
    list_display = ['date', 'user']
    list_filter = ['user', 'date', 'holdings__kind', 'holdings__asset']
    date_hierarchy = 'date'
    inlines = [HoldingInline, RateInline]
