from django.contrib import admin

from capital.models import Asset, Holding, Rate, Snapshot


class ReadOnly:
    """The pages of the site check what is typed and keep the rates together
    with the places; the admin would let a broken record in."""

    def has_add_permission(self, *args):
        return False

    def has_change_permission(self, *args):
        return False


class HoldingInline(ReadOnly, admin.TabularInline):
    model = Holding


class RateInline(ReadOnly, admin.TabularInline):
    model = Rate


@admin.register(Asset)
class AssetAdmin(ReadOnly, admin.ModelAdmin):
    list_display = ['name', 'symbol', 'user', 'show_reversed', 'volatile']
    list_filter = ['user', 'volatile', 'show_reversed']


@admin.register(Snapshot)
class SnapshotAdmin(ReadOnly, admin.ModelAdmin):
    list_display = ['date', 'user', 'saved_at']
    list_filter = ['user', 'date', 'holdings__kind', 'holdings__asset']
    date_hierarchy = 'date'
    inlines = [HoldingInline, RateInline]
