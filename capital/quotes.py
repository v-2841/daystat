import datetime
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from decimal import Context, Decimal


logger = logging.getLogger(__name__)

# wide enough to reach the last trading day over any holidays
LOOKBACK = '10d'
TIMEOUT = 8

# what the search shows, other finds are not something to own
KINDS = {
    'CRYPTOCURRENCY': 'криптовалюта',
    'EQUITY': 'акция',
    'ETF': 'фонд',
    'MUTUALFUND': 'фонд',
}


class QuoteError(Exception):
    """Yahoo Finance did not answer."""


class QuoteMissing(QuoteError):
    """Yahoo Finance has no price for the symbol."""


class QuoteForeign(QuoteError):
    """The price is in another currency, told by the message."""


@dataclass(frozen=True)
class Quote:
    # dollars for one unit, whichever way Yahoo Finance quotes the pair
    price: Decimal
    date: datetime.date
    name: str
    is_currency: bool

    @property
    def switches(self):
        """How a new asset is set up, as long as the user does not choose."""
        return {
            'volatile': not self.is_currency,
            # a rate below one is easier to read the other way round
            'show_reversed': self.price < 1,
        }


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
    # the prices are 32-bit floats, digits past the seventh are noise
    price = Decimal(f'{closes.iloc[-1]:.7g}') if len(closes) else Decimal()
    if not price.is_finite() or price <= 0:
        raise QuoteMissing(symbol)

    name = meta.get('shortName') or meta.get('longName') or symbol
    is_currency = meta.get('instrumentType') == 'CURRENCY'
    if is_currency and name.startswith('USD/'):
        # «USD/RUB» is roubles for a dollar
        price = Context(prec=9).divide(Decimal(1), price)
    elif meta.get('currency') != 'USD':
        raise QuoteForeign(meta.get('currency'))
    return Quote(price, closes.index[-1].date(), name, is_currency)


def get_quotes(symbols):
    """A quote, or the error instead of it, for every symbol."""
    def load(symbol):
        try:
            return get_quote(symbol)
        except QuoteError as error:
            return error

    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(zip(symbols, pool.map(load, symbols)))


def in_dollars(symbol, kind):
    """A guess by the symbol, the exact currency comes only with a quote."""
    if kind == 'CRYPTOCURRENCY':
        return symbol.endswith('-USD')
    # a foreign exchange is a suffix, «AAPL.DE»; London trades in dollars too
    return '.' not in symbol or symbol.endswith('.L')


def find_assets(query):
    """Coins, stocks, and funds found by a name or a part of the symbol."""
    # any other alphabet is a «bad request» for Yahoo Finance
    if not query or not query.isascii():
        return []
    import yfinance

    try:
        rows = yfinance.Search(
            query,
            max_results=20,
            news_count=0,
            lists_count=0,
            timeout=TIMEOUT,
        ).quotes
    except Exception as error:
        logger.exception('Yahoo Finance failed to search for %s', query)
        raise QuoteError(query) from error
    return [
        {
            'symbol': row['symbol'],
            'name': (row.get('longname') or row.get('shortname')
                     or row['symbol']).removesuffix(' USD'),
            'kind': KINDS[row['quoteType']],
        }
        for row in rows
        if row.get('quoteType') in KINDS
        and in_dollars(row['symbol'], row['quoteType'])
    ]
