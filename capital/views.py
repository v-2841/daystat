import datetime

from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from capital.catalog import CATALOG
from capital.forms import (AmountField, AssetForm, HoldingFormSet, RatesForm,
                           check_symbol)
from capital.models import DOLLAR, Asset, Holding, Rate, Snapshot
from capital.quotes import (Quote, QuoteError, QuoteMissing, find_assets,
                            get_quotes)
from capital.totals import Totals
from core.templatetags.ui import quantity, short_date, whole
from daystats.models import alphabetical


def user_assets(user):
    """The assets of a user by name; the dollar is always there, without
    adding it."""
    Asset.objects.get_or_create(
        user=user,
        symbol=DOLLAR,
        defaults={'name': 'Доллар'},
    )
    return sorted(
        Asset.objects.filter(user=user),
        key=lambda asset: alphabetical(asset.name),
    )


def user_snapshots(user):
    return Snapshot.objects.filter(user=user).prefetch_related(
        'holdings__asset',
        'rates__asset',
    )


def snapshot_rates(snapshot):
    return {rate.asset_id: rate.value for rate in snapshot.rates.all()}


def snapshot_context(current, previous):
    """The totals of a snapshot and how they moved since the previous one."""
    totals = Totals(current)
    return {
        'snapshot': current,
        'totals': totals,
        'change': totals.change_since(Totals(previous)) if previous else None,
    }


@login_required
def overview(request):
    history = list(user_snapshots(request.user))
    context = {
        # their current rates load after the page, see rates_api
        'assets': [
            asset for asset in user_assets(request.user)
            if not asset.is_dollar
        ],
        'today': timezone.localdate(),
        'tab': 'overview',
        'saved': request.GET.get('saved') == '1',
    }
    if history:
        context.update(snapshot_context(*(history + [None])[:2]))
    if len(history) > 1:
        points = [
            (item.date.isoformat(), Totals(item)) for item in reversed(history)
        ]
        context['chart'] = {
            'total': [(date, whole(item.total)) for date, item in points],
            'stable': [(date, whole(item.stable)) for date, item in points],
        }
    return render(request, 'capital/overview.html', context)


@login_required
def snapshots(request):
    history = [Totals(item) for item in user_snapshots(request.user)]
    rows = [
        {
            'totals': totals,
            'change': totals.total - previous.total if previous else None,
        }
        for totals, previous in zip(history, history[1:] + [None])
    ]
    context = {
        'rows': rows,
        # the latest record, to tell whether today has one
        'snapshot': history[0].snapshot if history else None,
        'today': timezone.localdate(),
        'tab': 'snapshots',
    }
    return render(request, 'capital/snapshots.html', context)


@login_required
def snapshot(request, pk):
    history = user_snapshots(request.user)
    current = get_object_or_404(history, pk=pk)
    previous = history.filter(date__lt=current.date).first()
    context = snapshot_context(current, previous)
    context['tab'] = 'snapshots'
    return render(request, 'capital/snapshot.html', context)


def save_snapshot(snapshot, holdings, rates):
    """The form lists every place of the day, so all of them are replaced."""
    snapshot.save()
    snapshot.holdings.all().delete()
    snapshot.rates.all().delete()
    Holding.objects.bulk_create(
        Holding(snapshot=snapshot, **row) for row in holdings.filled()
    )
    Rate.objects.bulk_create(
        Rate(snapshot=snapshot, asset=asset, value=rates.stored_rate(asset))
        for asset in rates.assets if asset in holdings.used_assets()
    )


def edit_snapshot(request, current, source, saved_url):
    """The form of the record of a day; a new one starts as a copy of the
    source, the previous record."""
    is_new = current.pk is None
    assets = user_assets(request.user)
    data = request.POST or None
    rows = [
        {
            'kind': holding.kind,
            'place': holding.place,
            'asset': holding.asset_id,
            'amount': holding.amount,
        }
        for holding in Totals(source).holdings
    ] if source else [{}]
    holdings = HoldingFormSet(
        data,
        prefix='holdings',
        initial=None if data else rows,
        form_kwargs={'assets': assets},
    )
    holdings.extra = len(rows)

    # the holdings are checked first: they tell which rates are required
    holdings_valid = bool(data) and holdings.is_valid()
    rates = RatesForm(
        data,
        assets=assets,
        used=holdings.used_assets() if data else set(),
        # a new record only hints at the old rates: saved by mistake, they
        # would lie
        previous=snapshot_rates(source) if source and is_new else {},
        saved={} if is_new else snapshot_rates(current),
    )
    # saved from another tab since this page was opened; the page comes back
    # with the new version, so sent once more it is a deliberate replacement
    stale = bool(data) and data.get('version', '') != current.version

    # everything is checked, to show every mistake at once
    if data and all([holdings_valid, rates.is_valid(), not stale]):
        save_snapshot(current, holdings, rates)
        return redirect(saved_url)
    context = {
        'holdings': holdings,
        'rates': rates,
        'snapshot': current,
        'stale': stale,
        'saved_total': Totals(current).total if stale and not is_new else None,
        # the current rates have nothing to do with an old record
        'loads_rates': is_new or current.date == timezone.localdate(),
        'assets': {
            asset.pk: {
                'dollar': asset.is_dollar,
                'perDollar': asset.show_reversed,
                'volatile': asset.volatile,
            }
            for asset in assets
        },
    }
    return render(request, 'capital/snapshot_edit.html', context)


def opened_date(request):
    """The day of a new record: the one its form was opened on, so a form
    left open past midnight still saves to its own day."""
    today = timezone.localdate()
    try:
        date = datetime.date.fromisoformat(request.POST.get('date', ''))
    except ValueError:
        return today
    return min(date, today)


# one transaction, begun with a write lock (see the settings): nothing gets in
# between the check of the version and the save
@login_required
@transaction.atomic
def snapshot_new(request):
    date = opened_date(request)
    history = user_snapshots(request.user)
    # one record a day: a second one that day is an edit of the first
    current = history.filter(date=date).first()
    if current and request.method != 'POST':
        return redirect('capital:snapshot_edit', pk=current.pk)
    return edit_snapshot(
        request,
        current or Snapshot(user=request.user, date=date),
        source=current or history.filter(date__lt=date).first(),
        saved_url=f'{reverse("capital:overview")}?saved=1',
    )


@login_required
@transaction.atomic
def snapshot_edit(request, pk):
    current = get_object_or_404(user_snapshots(request.user), pk=pk)
    return edit_snapshot(
        request,
        current,
        source=current,
        saved_url=reverse('capital:snapshot', args=[pk]),
    )


@login_required
@require_POST
def snapshot_delete(request, pk):
    get_object_or_404(Snapshot, pk=pk, user=request.user).delete()
    return redirect('capital:snapshots')


@login_required
def rates_api(request):
    """The current rates of the asked assets, to show and for the form."""
    try:
        pks = [int(pk) for pk in request.GET.getlist('asset')]
    except ValueError:
        raise Http404('Неверный запрос курсов')
    assets = Asset.objects.filter(
        user=request.user,
        pk__in=pks,
    ).exclude(symbol=DOLLAR)
    quotes = get_quotes([asset.symbol for asset in assets])
    rates = {}
    for asset in assets:
        quote = quotes[asset.symbol]
        if isinstance(quote, Quote):
            rate = asset.shown_rate(quote.price)
            rates[asset.rate_key] = {
                'value': AmountField().prepare_value(rate),
                'text': f'{quantity(rate)} {asset.rate_unit}',
                'note': f'Yahoo, {short_date(quote.date)}',
            }
        elif isinstance(quote, QuoteMissing):
            rates[asset.rate_key] = {'error': 'У Yahoo нет курса'}
        else:
            rates[asset.rate_key] = {'error': 'Yahoo не отвечает'}
    return JsonResponse({'rates': rates})


@login_required
def assets(request):
    form = AssetForm(request.POST or None, instance=Asset(user=request.user))
    if request.method == 'POST' and form.is_valid():
        form.save()
        return redirect('capital:assets')
    context = {
        'assets': user_assets(request.user),
        'form': form,
        'catalog': CATALOG,
        'tab': 'assets',
    }
    return render(request, 'capital/assets.html', context)


@login_required
def asset_search_api(request):
    """The hints of Yahoo Finance; those of the catalog are in the page."""
    try:
        found = find_assets(request.GET.get('q', '').strip())
    except QuoteError:
        return JsonResponse({'error': 'Поиск Yahoo Finance не отвечает'})
    return JsonResponse({'found': found})


@login_required
def asset_check_api(request):
    """What Yahoo Finance knows about a symbol, shown before saving it."""
    symbol = request.GET.get('symbol', '').strip().upper()
    try:
        quote = check_symbol(symbol, request.user)
    except ValidationError as error:
        return JsonResponse({'error': error.message})
    asset = Asset(symbol=symbol, **quote.switches)
    rate = quantity(asset.shown_rate(quote.price))
    return JsonResponse({
        'found': f'{quote.name}: {rate} {asset.rate_unit}',
        'switches': quote.switches,
    })


@login_required
def asset_edit(request, pk):
    asset = get_object_or_404(
        Asset.objects.annotate(count=Count('holdings')),
        pk=pk,
        user=request.user,
    )
    form = AssetForm(request.POST or None, instance=asset)
    if request.method == 'POST' and form.is_valid():
        form.save()
        return redirect('capital:assets')
    context = {
        'form': form,
        'catalog': CATALOG,
        'asset': asset,
    }
    return render(request, 'capital/asset_edit.html', context)


@login_required
@require_POST
def asset_delete(request, pk):
    # an asset in use stays: the old records are counted with it
    get_object_or_404(
        Asset.objects.exclude(symbol=DOLLAR),
        pk=pk,
        user=request.user,
        holdings=None,
    ).delete()
    return redirect('capital:assets')
