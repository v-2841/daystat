from collections import defaultdict
from decimal import Decimal

from daystats.models import alphabetical


class Totals:
    """A snapshot counted in dollars at its own rates."""

    def __init__(self, snapshot):
        self.snapshot = snapshot
        self.rates = sorted(
            snapshot.rates.all(),
            key=lambda rate: alphabetical(rate.asset.name),
        )
        self.prices = {rate.asset_id: rate.price for rate in self.rates}
        self.amounts = defaultdict(Decimal)
        self.total = Decimal()
        self.volatile = Decimal()
        holdings = list(snapshot.holdings.all())
        for holding in holdings:
            asset = holding.asset
            if asset.is_dollar:
                self.prices[asset.pk] = Decimal(1)
            holding.dollars = holding.signed_amount * self.prices[asset.pk]
            self.amounts[asset.pk] += holding.signed_amount
            self.total += holding.dollars
            if asset.volatile:
                self.volatile += holding.dollars
        # the order on every page: by kind, then place, the larger sum first
        self.holdings = sorted(
            holdings,
            key=lambda holding: (
                alphabetical(holding.get_kind_display()),
                alphabetical(holding.place),
                -abs(holding.dollars),
            ),
        )
        groups = defaultdict(list)
        for holding in self.holdings:
            groups[holding.get_kind_display()].append(holding)
        self.groups = [
            {
                'name': name,
                'total': sum(holding.dollars for holding in holdings),
                'holdings': holdings,
            }
            for name, holdings in groups.items()
        ]

    @property
    def stable(self):
        return self.total - self.volatile

    def change_since(self, previous):
        """How the total moved and why: the rates or the money itself."""
        total = self.total - previous.total
        # what the old amounts gained at the new rates; an asset that is gone
        # has no new rate, so all of it counts as money taken out
        by_rates = sum(
            (
                amount * (self.prices[asset] - previous.prices[asset])
                for asset, amount in previous.amounts.items()
                if asset in self.prices
            ),
            # the two records may have no asset in common
            Decimal(),
        )
        return {
            'date': previous.snapshot.date,
            'total': total,
            'by_rates': by_rates,
            'by_money': total - by_rates,
        }
