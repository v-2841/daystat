import datetime
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from decimal import Decimal


logger = logging.getLogger(__name__)

# wide enough to reach the last trading day over any holidays
LOOKBACK = '10d'
TIMEOUT = 8


class QuoteError(Exception):
    """Yahoo Finance did not answer."""


class QuoteMissing(QuoteError):
    """Yahoo Finance has no price for the symbol."""


@dataclass(frozen=True)
class Quote:
    price: Decimal
    date: datetime.date
    currency: str
    kind: str
    name: str

    @property
    def is_currency(self):
        return self.kind == 'CURRENCY'

    @property
    def inverted(self):
        """Priced in units per dollar: the pair is «USD/RUB»."""
        return self.is_currency and self.name.startswith('USD/')

    @property
    def is_dollar_pair(self):
        return self.inverted or self.currency == 'USD'


def get_quote(symbol):
    """The price of the symbol right now, or the last one known."""
    # imported on first use: it brings pandas, and no other page needs it
    import yfinance
    from yfinance.exceptions import YFTickerMissingError

    # by default an unknown symbol and a lost connection look the same
    yfinance.config.debug.hide_exceptions = False
    try:
        ticker = yfinance.Ticker(symbol)
        # the close of an unfinished day is the current price
        closes = ticker.history(
            period=LOOKBACK,
            timeout=TIMEOUT,
        )['Close'].dropna()
        meta = ticker.history_metadata
    # ValueError: the symbol looks like an ISIN, but there is no such one
    except (YFTickerMissingError, ValueError) as error:
        raise QuoteMissing(symbol) from error
    # network, rate limit or a changed answer: the rate is typed by hand then
    except Exception as error:
        logger.exception('Yahoo Finance failed on %s', symbol)
        raise QuoteError(symbol) from error
    if closes.empty:
        raise QuoteMissing(symbol)

    return Quote(
        # the prices are 32-bit floats, digits past the seventh are noise
        price=Decimal(f'{closes.iloc[-1]:.7g}'),
        date=closes.index[-1].date(),
        currency=meta.get('currency') or '',
        kind=meta.get('instrumentType') or '',
        name=meta.get('shortName') or meta.get('longName') or symbol,
    )


def get_quotes(symbols):
    """A quote, or the error instead of it, for every symbol."""
    def load(symbol):
        try:
            return get_quote(symbol)
        except QuoteError as error:
            return error

    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(zip(symbols, pool.map(load, symbols)))
