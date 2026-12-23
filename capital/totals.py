from collections import defaultdict
from decimal import Decimal

from capital.models import Holding


class Totals:
    """A snapshot counted in dollars at its own rates."""

    def __init__(self, snapshot):
        self.snapshot = snapshot
        self.prices = {
            rate.asset_id: rate.price for rate in snapshot.rates.all()
        }
        self.amounts = defaultdict(Decimal)
        self.total = Decimal()
        self.volatile = Decimal()
        groups = {kind: [] for kind in Holding.Kind}
        for holding in snapshot.holdings.all():
            asset = holding.asset
            if asset.is_dollar:
                self.prices[asset.pk] = Decimal(1)
            holding.dollars = holding.signed_amount * self.prices[asset.pk]
            self.amounts[asset.pk] += holding.signed_amount
            self.total += holding.dollars
            if asset.volatile:
                self.volatile += holding.dollars
            groups[holding.kind].append(holding)
        self.groups = [
            {
                'name': kind.label,
                'total': sum(holding.dollars for holding in holdings),
                'holdings': sorted(
                    holdings,
                    key=lambda holding: holding.dollars,
                    reverse=True,
                ),
            }
            for kind, holdings in groups.items() if holdings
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
