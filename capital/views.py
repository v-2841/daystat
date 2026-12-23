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
from capital.models import DOLLAR, Asset, Rate, Snapshot
from capital.quotes import (Quote, QuoteError, QuoteMissing, find_assets,
                            get_quotes)
from capital.totals import Totals
from core.templatetags.ui import quantity, short_date, whole
from daystats.models import alphabetical


def user_assets(user):
    """The assets of a user; the dollar is always there, without adding it."""
    Asset.objects.get_or_create(
        user=user,
        symbol=DOLLAR,
        defaults={'name': 'Доллар'},
    )
    return Asset.objects.filter(user=user)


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
        'assets': sorted(
            Asset.objects.filter(user=request.user).exclude(symbol=DOLLAR),
            key=lambda asset: alphabetical(asset.name),
        ),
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


def edit_snapshot(request, current, source=None):
    """The form of a snapshot; a new one starts as a copy of the source."""
    is_new = current.pk is None
    assets = user_assets(request.user)
    data = request.POST or None
    copied = [
        {
            'kind': holding.kind,
            'place': holding.place,
            'asset': holding.asset_id,
            'amount': holding.amount,
        }
        for holding in Totals(source).holdings
    ] if source and not data else None
    holdings = HoldingFormSet(
        data,
        instance=current,
        initial=copied,
        form_kwargs={'assets': assets},
    )
    if is_new:
        holdings.extra = len(copied or [None])

    # the holdings are checked first: they tell which rates are required
    holdings_valid = bool(data) and holdings.is_valid()
    used = holdings.used_assets() if data else set()
    rates = RatesForm(
        data,
        assets=assets,
        used=used,
        # a new snapshot only hints at the old rates: saved by mistake,
        # they would lie
        previous=snapshot_rates(source) if source else {},
        saved={} if is_new else snapshot_rates(current),
    )

    # both are checked, to show every mistake at once
    if data and all([holdings_valid, rates.is_valid()]):
        with transaction.atomic():
            if is_new:
                # the form sent again, after «back» in the browser: it lists
                # all the places, so it replaces the record of that day
                Snapshot.objects.filter(
                    user=current.user,
                    date=current.date,
                ).delete()
            current.save()
            holdings.save()
            for asset, value in rates.values(used):
                Rate.objects.update_or_create(
                    snapshot=current,
                    asset=asset,
                    defaults={'value': value},
                )
            # judged by the saved holdings and not by the form: one added in
            # another tab is not on it, and without a rate it has no price
            Rate.objects.filter(snapshot=current).exclude(
                asset__in=current.holdings.values('asset'),
            ).delete()
        return None
    context = {
        'holdings': holdings,
        'rates': rates,
        'snapshot': current,
        'assets': {
            asset.pk: {
                'dollar': asset.is_dollar,
                'perDollar': asset.shown_per_dollar,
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


@login_required
def snapshot_new(request):
    date = opened_date(request)
    history = user_snapshots(request.user)
    # one record a day: a second one that day is an edit of the first
    taken = history.filter(date=date).first()
    if taken and request.method != 'POST':
        return redirect('capital:snapshot_edit', pk=taken.pk)
    current = Snapshot(user=request.user, date=date)
    previous = history.filter(date__lt=date).first()
    return (edit_snapshot(request, current, source=previous)
            or redirect(f'{reverse("capital:overview")}?saved=1'))


@login_required
def snapshot_edit(request, pk):
    current = get_object_or_404(user_snapshots(request.user), pk=pk)
    return (edit_snapshot(request, current)
            or redirect('capital:snapshot', pk=current.pk))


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
            rates[asset.pk] = {
                'value': AmountField().prepare_value(rate),
                'text': f'{quantity(rate)} {asset.rate_unit}',
                'note': f'Yahoo, {short_date(quote.date)}',
            }
        elif isinstance(quote, QuoteMissing):
            rates[asset.pk] = {'error': 'У Yahoo нет курса'}
        else:
            rates[asset.pk] = {'error': 'Yahoo не отвечает'}
    return JsonResponse({'rates': rates})


@login_required
def assets(request):
    own_assets = user_assets(request.user)
    form = AssetForm(request.POST or None, instance=Asset(user=request.user))
    if request.method == 'POST' and form.is_valid():
        form.save()
        return redirect('capital:assets')
    context = {
        'assets': sorted(
            own_assets,
            key=lambda asset: alphabetical(asset.name),
        ),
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
    asset = Asset(
        symbol=symbol,
        inverted=quote.inverted,
        # a rate below one is easier to read the other way round
        show_reversed=quote.price < 1,
    )
    rate = quantity(asset.shown_rate(quote.price))
    return JsonResponse({
        'found': f'{quote.name}: {rate} {asset.rate_unit}',
        'volatile': not quote.is_currency,
        'reversed': asset.show_reversed,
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
