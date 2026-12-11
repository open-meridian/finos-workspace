"""Each source's widgets: three or four, chosen by the data types its
datasets declare, each reading one dataset of the source by name.

| Declared type | Widget | Read |
|---|---|---|
| Price | Latest prices | `list_prices` |
| Price or Bar | Price history | `list_bars`, else `list_prices` |
| Quote | Quotes | `list_quotes` |
| Trade | Recent trades | `list_trades` |
| Rate | Rates | `list_rates` |
| Rate | Rate history | `list_rates` |
| Outcome | Markets | `list_outcomes`, `list_prices` |
| ListedSeries, Statistic | Option chain | `list_expirations`, `list_series` |

Quotes and recent trades are left out while this plugin holds no standing
want (`HOLDS_STANDING_WANTS`).

No read lists the instruments a dataset holds (every one names its
subjects), so each widget takes them as a parameter, in the lookup's
grammar, with a default for the source where it has one. A dataset that
holds nothing for them says so in one line naming it; only a refusal reads
as one.
"""

from __future__ import annotations

import html
import math
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from urllib.parse import quote

import meridian
from meridian.plugin.v1 import operations_pb2 as ops

from .lake import NS, REASONS, Lake, Listed, Refused, Source, moment, now_ns

#: The pages of one read a widget reads at most.
PAGES = 4
DAY = 86_400 * NS


@dataclass(frozen=True)
class Kind:
    """One kind of widget: its title, what it shows, the declared types that
    offer it, and whether it reads one instrument or several."""

    key: str
    title: str
    about: str
    types: frozenset[str]
    one: bool = False


LATEST = Kind("latest_prices", "Latest prices", "each instrument's last price, its kind, time and confidence where stated", frozenset({"Price"}))
HISTORY = Kind("price_history", "Price history", "one instrument's prices over 180 days as a line, from its bars where the dataset records them", frozenset({"Price", "Bar"}), one=True)
QUOTES = Kind("quotes", "Quotes", "each instrument's latest bid, ask and spread", frozenset({"Quote"}))
TRADES = Kind("recent_trades", "Recent trades", "the last trades of the past seven days, newest first", frozenset({"Trade"}))
RATES = Kind("rates", "Rates", "each series' latest rate, and a curve where one series holds several tenors", frozenset({"Rate"}))
RATE_HISTORY = Kind("rate_history", "Rate history", "one series' rates over a year as a line, with its percentiles where declared", frozenset({"Rate"}), one=True)
MARKETS = Kind("markets", "Markets", "each contract's last price as a probability, and its outcome once settled", frozenset({"Outcome"}))
CHAIN = Kind("option_chain", "Option chain", "one underlying's expirations, and the strikes of the nearest", frozenset({"ListedSeries", "Statistic"}), one=True)

KINDS = {kind.key: kind for kind in (LATEST, HISTORY, QUOTES, TRADES, RATES, RATE_HISTORY, MARKETS, CHAIN)}

#: The order a source's widgets are picked in: where it lists contracts,
#: their markets first (they show each last price); where it lists option
#: series, the chain before quotes; else the table's order.
ORDER = (LATEST, HISTORY, QUOTES, TRADES, RATES, RATE_HISTORY, MARKETS, CHAIN)
EVENTS = (MARKETS, HISTORY, QUOTES, TRADES, RATES, RATE_HISTORY)
OPTIONS = (LATEST, HISTORY, CHAIN, TRADES, QUOTES, RATES, RATE_HISTORY)
MOST = 4

#: Whether this plugin holds a standing want. Quotes and recent trades read
#: live and stream datasets, which keep rows only while a standing want holds
#: them, so a widget's one-off read finds none: until this plugin can hold
#: one, no source's app shows them. Their code stays, and returns with this.
HOLDS_STANDING_WANTS = False
WANTED = (QUOTES, TRADES)


def declared(dataset: Listed) -> frozenset[str]:
    """The data types a dataset declares, by short name; one declaring none
    records prices."""
    if not dataset.types:
        return frozenset({"Price"})
    return frozenset(each.removeprefix("meridian.v1.").split(".")[0] for each in dataset.types)


def pick(source: Source) -> list[tuple[Kind, Listed]]:
    """A source's widgets: at most four, each with the first of its entitled
    datasets that declares a type it reads and has instruments set for it,
    else the first (a history from bars where one records them)."""
    held = [each for each in source.datasets if each.entitled]
    types = frozenset().union(*(declared(each) for each in held)) if held else frozenset()
    order = EVENTS if "Outcome" in types else OPTIONS if types & CHAIN.types else ORDER
    out: list[tuple[Kind, Listed]] = []
    for kind in order:
        if not types & kind.types or (kind in WANTED and not HOLDS_STANDING_WANTS):
            continue
        first = [each for each in held if declared(each) & kind.types]
        if kind is HISTORY:
            first = [each for each in first if "Bar" in declared(each)] or first
        first = [each for each in first if (each.dataset, kind.key) in DEFAULTS] or first
        out.append((kind, first[0]))
        if len(out) == MOST:
            break
    return out


#: The instruments each dataset's widgets start on, by dataset and widget
#: kind: a person changes them in each widget's parameter, and a dataset with
#: none here starts empty. These are the instruments the dev deployment's
#: master holds; a firm's deployment sets its own.
DEFAULTS: dict[tuple[str, str], str] = {
    ("tiingo:daily", LATEST.key): "symbol:VIGIX@tiingo",
    ("tiingo:daily", HISTORY.key): "symbol:VIGIX@tiingo",
    ("ecb:ecb_fx", LATEST.key): "EUR",
    ("ecb:ecb_fx", HISTORY.key): "EUR/USD",
    ("ecb:ecb_estr", RATES.key): "symbol:ESTR@ecb",
    ("ecb:ecb_estr", RATE_HISTORY.key): "symbol:ESTR@ecb",
    ("fed-board:daily", LATEST.key): "USD, EUR",
    ("fed-board:daily", HISTORY.key): "EUR/USD",
    ("fed-board:fed_h15", RATES.key): "symbol:Daily Treasury Par Yield Curve Rates@ustreasury",
    ("fed-board:fed_h15", RATE_HISTORY.key): "symbol:Daily Treasury Par Yield Curve Rates@ustreasury",
    ("fred:fred_public", RATES.key): "symbol:FOMC target range upper bound@frb, symbol:FOMC target range lower bound@frb",
    ("fred:fred_public", RATE_HISTORY.key): "symbol:FOMC target range upper bound@frb",
    ("ny-fed:nyfed_rates", RATES.key): "symbol:SOFR@nyfed",
    ("ny-fed:nyfed_rates", RATE_HISTORY.key): "symbol:SOFR@nyfed",
    ("us-treasury:ust_bills", RATES.key): "symbol:Daily Treasury Bill Rates@ustreasury",
    ("us-treasury:ust_bills", RATE_HISTORY.key): "symbol:Daily Treasury Bill Rates@ustreasury",
    ("oanda:daily", LATEST.key): "EUR",
    ("oanda:daily", HISTORY.key): "EUR/USD",
    ("truefx:daily", LATEST.key): "EUR",
    ("truefx:daily", HISTORY.key): "EUR/USD",
    ("kraken:daily", LATEST.key): "EUR, USD",
    ("kraken:daily", HISTORY.key): "EUR/USD",
    # TQQQ, the one listed security the dev master holds, by its FIGI.
    **{
        (dataset, kind.key): "BBG000QBB0J3"
        for dataset in ("alpaca:daily", "tradier:daily", "tradier:options")
        for kind in ORDER
    },
    ("pyth:rates", RATES.key): "symbol:Daily Treasury Par Yield Curve Rates@ustreasury",
    ("pyth:rates", RATE_HISTORY.key): "symbol:Daily Treasury Par Yield Curve Rates@ustreasury",
}


def default_instruments(dataset: str, kind: Kind) -> str:
    """The instruments a widget of `kind` reading `dataset` starts on; empty
    where there are none."""
    return DEFAULTS.get((dataset, kind.key), "")


def descriptors(source: Source) -> dict[str, dict[str, Any]]:
    """A source's folder: its picked widgets, each naming its dataset."""
    out: dict[str, dict[str, Any]] = {}
    for kind, dataset in pick(source):
        out[f"{kind.key}__{_slug(dataset.dataset)}"] = {
            # Titled by its source's name, as the lake lists it; the dataset's
            # key is in its description.
            "name": f"{kind.title}: {source.name}",
            "description": f"{kind.title} from {dataset.dataset}: {kind.about}",
            "category": source.name,
            "subCategory": kind.title,
            "type": "html",
            "endpoint": f"{kind.key}/{quote(dataset.dataset, safe='')}",
            "gridData": {"w": 20, "h": 12},
            "source": dataset.dataset,
            "raw": True,
            "params": [
                {
                    "paramName": "instruments",
                    "type": "text",
                    "label": "Instrument" if kind.one else "Instruments",
                    "description": (
                        "An ISO 4217 code or a pair, a FIGI, an ISIN, a ticker, an instrument's ID, "
                        "or scheme:value@source"
                        + ("" if kind.one else "; several separated by commas")
                    ),
                    "value": default_instruments(dataset.dataset, kind),
                }
            ],
        }
    return out


def about(source: Source) -> str:
    """What a source's app shows, for its card."""
    titles = [kind.title for kind, _ in pick(source)]
    if not titles:
        return f"{source.name}: no dataset of its declares a type a widget here reads."
    shown = ", ".join(titles[:-1]) + (" and " if len(titles) > 1 else "") + titles[-1]
    return f"{source.name}'s {shown.lower()}, each read from one dataset it names"


def _slug(text: str) -> str:
    return re.sub(r"[^0-9a-z]+", "_", text.lower()).strip("_")


# The reads.


@dataclass(frozen=True)
class Subject:
    label: str
    instrument_id: str
    #: A pair's quote currency, which the prices shown are filtered to.
    quoted: str = ""


async def _held(lake: Lake, dataset: str) -> Listed:
    listed = {each.dataset: each for each in await lake.sources.listed()}
    held = listed.get(dataset)
    if held is None:
        raise Refused(
            f"This plugin reads no dataset {dataset}: a deployment admin licenses it "
            "and entitles this plugin to it on Data sources."
        )
    if not held.entitled:
        raise Refused(
            f"This plugin is not entitled to {dataset}: a deployment admin entitles it on Data sources."
        )
    return held


#: A bare word: one token with no scheme, pair or space in it.
_BARE = re.compile(r"[^\s/:@]+")


async def subjects(lake: Lake, text: str, source: str = "") -> tuple[list[Subject], list[str]]:
    """The instruments a widget's parameter names, and the tokens the master
    holds none for: each in the lookup's grammar, or `scheme:value`, or
    `scheme:value@source`. In a source's widget a bare word is tried first
    as that source's own symbol, `symbol:<word>@<source>`."""
    found: list[Subject] = []
    missing: list[str] = []
    for token in (each.strip() for each in text.replace(";", ",").split(",")):
        if not token:
            continue
        scheme, colon, rest = token.partition(":")
        if colon and scheme.isidentifier() and rest:
            value, _, src = rest.partition("@")
            read = await lake.resolve_identifier(
                identifiers=[meridian.Identifier(scheme=scheme, value=value, source=src)]
            )
            if read.found:
                instrument = str(read.instrument_id)
                found.append(Subject(await _described(lake, instrument) or value, instrument))
            else:
                missing.append(token)
            continue
        if source and _BARE.fullmatch(token):
            read = await lake.resolve_identifier(
                identifiers=[meridian.Identifier(scheme="symbol", value=token, source=source)]
            )
            if read.found:
                found.append(Subject(token, str(read.instrument_id)))
                continue
        held = await lake._lookup(token)
        if not held:
            missing.append(token)
            continue
        codes = [each.asked for each in held]
        if len(held) == 2 and len(codes[0]) == 3 and len(codes[1]) == 3:
            # A pair: the base priced in the quote currency.
            found.append(Subject(token.upper(), held[0].instrument_id, codes[1]))
        else:
            found += [Subject(each.asked, each.instrument_id) for each in held]
    return found, missing


async def _described(lake: Lake, instrument_id: str) -> str:
    """How the master describes an instrument; empty where it holds none."""
    record = await lake.resolve_instrument(instrument_id=instrument_id)
    return record.instrument.description.strip() if record.found else ""


def _refs(chosen: list[Subject]) -> list[meridian.SubjectRef]:
    return [meridian.SubjectRef(entity_id=each.instrument_id) for each in chosen]


def _named(dataset: str) -> dict[str, Any]:
    return {"sources": ops.SourceChoice(named_datasets=[dataset])}


def _subject_of(meta: Any) -> str:
    return meta.subjects[0].entity_id if meta.subjects else ""


def _enum(message: Any, name: str) -> str:
    field = message.DESCRIPTOR.fields_by_name[name]
    value = field.enum_type.values_by_number.get(getattr(message, name))
    if value is None or value.number == 0:
        return ""
    prefix = field.enum_type.values[0].name.removesuffix("UNSPECIFIED")
    return value.name.removeprefix(prefix).replace("_", " ").lower()


async def _money(lake: Lake, message: Any, name: str) -> tuple[Decimal | None, str]:
    if not message.HasField(name):
        return None, ""
    money = getattr(message, name)
    if not money.HasField("amount"):
        return None, ""
    code = money.currency_code or (await lake.code_of(money.instrument_id) if money.instrument_id else "")
    return meridian.as_decimal(money.amount), code


def _number(message: Any, name: str) -> Decimal | None:
    return meridian.as_decimal(getattr(message, name)) if message.HasField(name) else None


def _tenor(tenor: Any) -> str:
    unit = _enum(tenor, "unit")
    if not unit:
        return ""
    short = {"day": "D", "week": "W", "month": "M", "year": "Y"}
    if unit in short:
        return f"{tenor.count}{short[unit]}"
    return unit


def _months(tenor: Any) -> float:
    unit = _enum(tenor, "unit")
    per = {"day": 1 / 30, "week": 7 / 30, "month": 1, "year": 12, "overnight": 1 / 30}
    return tenor.count * per.get(unit, 0) if unit not in ("overnight", "tom next", "spot next") else per.get(unit, 0)


class Empty(Exception):
    """A dataset that holds nothing for what was asked: said in one line."""


async def _pages(read: Callable[..., Awaitable[Any]], rows: str, unanswered: list[Any], **asked: Any) -> list[Any]:
    out: list[Any] = []
    cursor = ""
    for _ in range(PAGES):
        page = await read(cursor=cursor, **asked)
        out += list(getattr(page, rows))
        unanswered += list(getattr(page, "unanswered", []))
        cursor = getattr(page, "next_cursor", "")
        if not cursor:
            break
    return out


def _empty_or_refused(dataset: str, what: str, chosen: list[Subject], unanswered: list[Any]) -> Empty:
    """Nothing read: a refusal where the lake refused, else a note."""
    refused = sorted({each.dataset or dataset for each in unanswered if each.reason == ops.UNANSWERED_REASON_NOT_ENTITLED})
    if refused:
        raise Refused(
            f"This plugin is not entitled to {', '.join(refused)}: a deployment admin entitles it on Data sources."
        )
    reasons = sorted({REASONS.get(each.reason, "not answered") for each in unanswered})
    why = f" ({'; '.join(reasons)})" if reasons else ""
    named = ", ".join(each.label for each in chosen)
    return Empty(f"{dataset} holds no {what} for {named} yet{why}.")


def _labels(chosen: list[Subject]) -> dict[str, str]:
    return {each.instrument_id: each.label for each in chosen}


async def _chosen(lake: Lake, held: Listed, kind: Kind, text: str | None) -> list[Subject]:
    """The instruments asked; where the parameter is not sent, the source's
    default."""
    dataset, one = held.dataset, kind.one
    if text is None:
        text = default_instruments(dataset, kind)
    if not text.strip():
        raise Empty(f"Name an instrument in this widget's parameter to read {dataset}.")
    chosen, missing = await subjects(lake, text, held.instance)
    if not chosen:
        raise Empty(f"The deployment's master holds no instrument for {', '.join(missing)}, so {dataset} is not read.")
    return chosen[:1] if one else chosen[:50]


async def latest_prices(lake: Lake, dataset: str, text: str | None) -> list[dict[str, Any]]:
    held = await _held(lake, dataset)
    chosen = await _chosen(lake, held, LATEST, text)
    unanswered: list[Any] = []
    prices = await _pages(lake.sources.list_prices, "prices", unanswered, subjects=_refs(chosen), **_named(dataset))
    labels = _labels(chosen)
    latest: dict[tuple[str, str, str], dict[str, Any]] = {}
    for price in prices:
        value, code = await _money(lake, price, "price")
        subject = _subject_of(price.meta)
        key = (subject, _enum(price, "kind"), code)
        if key in latest and latest[key]["_at"] >= price.meta.valid_from_ns:
            continue
        latest[key] = {
            "_at": price.meta.valid_from_ns,
            "instrument": labels.get(subject, subject),
            "kind": key[1],
            "price": value,
            "currency": code,
            "confidence": _number(price, "confidence"),
            "business_date": price.meta.business_date,
            "time": moment(price.meta.valid_from_ns),
            "dataset": dataset,
        }
    if not latest:
        raise _empty_or_refused(dataset, "prices", chosen, unanswered)
    return [{k: v for k, v in row.items() if k != "_at"} for row in sorted(latest.values(), key=lambda r: (r["instrument"], r["currency"], r["kind"]))]


async def price_history(lake: Lake, dataset: str, text: str | None) -> list[dict[str, Any]]:
    held = await _held(lake, dataset)
    chosen = await _chosen(lake, held, HISTORY, text)
    now = now_ns()
    window = {"valid_from_ns": now - 180 * DAY, "valid_until_ns": now, **_named(dataset)}
    unanswered: list[Any] = []
    rows: list[dict[str, Any]] = []
    if "Bar" in declared(held):
        for bar in await _pages(lake.sources.list_bars, "bars", unanswered, subjects=_refs(chosen), interval_ns=DAY, **window):
            close, code = await _money(lake, bar, "close")
            rows.append({"time": moment(bar.meta.valid_from_ns), "business_date": bar.meta.business_date, "value": close, "currency": code, "volume": _number(bar, "volume"), "dataset": dataset})
    else:
        quoted = chosen[0].quoted
        rank = {"close": 0, "settlement": 1, "last": 2, "mid": 3}
        by_kind: dict[str, list[dict[str, Any]]] = {}
        for price in await _pages(lake.sources.list_prices, "prices", unanswered, subjects=_refs(chosen), **window):
            value, code = await _money(lake, price, "price")
            if quoted and code != quoted:
                continue
            kind = _enum(price, "kind")
            by_kind.setdefault(f"{kind}|{code}", []).append({"time": moment(price.meta.valid_from_ns), "business_date": price.meta.business_date, "value": value, "currency": code, "kind": kind, "dataset": dataset})
        if by_kind:
            best = min(by_kind, key=lambda key: (rank.get(key.split("|")[0], 9), key))
            rows = by_kind[best]
    if not rows:
        raise _empty_or_refused(dataset, "prices", chosen, unanswered)
    return sorted(rows, key=lambda row: row["time"])


async def quotes(lake: Lake, dataset: str, text: str | None) -> list[dict[str, Any]]:
    held = await _held(lake, dataset)
    chosen = await _chosen(lake, held, QUOTES, text)
    unanswered: list[Any] = []
    read = await _pages(lake.sources.list_quotes, "quotes", unanswered, subjects=_refs(chosen), **_named(dataset))
    labels = _labels(chosen)
    latest: dict[str, Any] = {}
    for each in read:
        subject = _subject_of(each.meta)
        if subject not in latest or latest[subject].meta.valid_from_ns < each.meta.valid_from_ns:
            latest[subject] = each
    rows = []
    for subject, each in sorted(latest.items(), key=lambda item: labels.get(item[0], item[0])):
        bid, code = await _money(lake, each, "bid")
        ask, code_ask = await _money(lake, each, "ask")
        rows.append({
            "instrument": labels.get(subject, subject),
            "bid": bid,
            "ask": ask,
            "spread": ask - bid if bid is not None and ask is not None else None,
            "currency": code or code_ask,
            "time": moment(each.meta.valid_from_ns),
            "dataset": dataset,
        })
    if not rows:
        raise _empty_or_refused(dataset, "quotes", chosen, unanswered)
    return rows


async def recent_trades(lake: Lake, dataset: str, text: str | None) -> list[dict[str, Any]]:
    held = await _held(lake, dataset)
    chosen = await _chosen(lake, held, TRADES, text)
    now = now_ns()
    unanswered: list[Any] = []
    read = await _pages(lake.sources.list_trades, "trades", unanswered, subjects=_refs(chosen), valid_from_ns=now - 7 * DAY, valid_until_ns=now, **_named(dataset))
    labels = _labels(chosen)
    newest = sorted((each for each in read if not each.cancelled), key=lambda each: each.meta.valid_from_ns, reverse=True)[:50]
    rows = []
    for each in newest:
        price, code = await _money(lake, each, "price")
        subject = _subject_of(each.meta)
        rows.append({
            "instrument": labels.get(subject, subject),
            "price": price,
            "currency": code,
            "quantity": _number(each, "quantity"),
            "aggressor": _enum(each, "aggressor"),
            "time": moment(each.meta.valid_from_ns),
            "dataset": dataset,
        })
    if not rows:
        raise _empty_or_refused(dataset, "trades in the past seven days", chosen, unanswered)
    return rows


def _rate_row(rate: Any, label: str, dataset: str) -> dict[str, Any]:
    return {
        "series": label,
        "kind": _enum(rate, "kind"),
        "tenor": _tenor(rate.tenor) if rate.HasField("tenor") else "",
        "value": meridian.as_decimal(rate.value.value) if rate.HasField("value") else None,
        "business_date": rate.meta.business_date,
        "time": moment(rate.meta.valid_from_ns),
        "percentiles": {str(each.percentile): meridian.as_decimal(each.value) for each in rate.percentiles},
        "dataset": dataset,
        "_months": _months(rate.tenor) if rate.HasField("tenor") else 0.0,
        "_at": rate.meta.valid_from_ns,
    }


async def rates(lake: Lake, dataset: str, text: str | None) -> list[dict[str, Any]]:
    held = await _held(lake, dataset)
    chosen = await _chosen(lake, held, RATES, text)
    unanswered: list[Any] = []
    read = await _pages(lake.sources.list_rates, "rates", unanswered, subjects=_refs(chosen), **_named(dataset))
    labels = _labels(chosen)
    latest: dict[tuple[str, str, str], dict[str, Any]] = {}
    for each in read:
        subject = _subject_of(each.meta)
        row = _rate_row(each, labels.get(subject, subject), dataset)
        key = (subject, row["kind"], row["tenor"])
        if key not in latest or latest[key]["_at"] < row["_at"]:
            latest[key] = row
    if not latest:
        raise _empty_or_refused(dataset, "rates", chosen, unanswered)
    return sorted(latest.values(), key=lambda row: (row["series"], row["kind"], row["_months"]))


async def rate_history(lake: Lake, dataset: str, text: str | None) -> list[dict[str, Any]]:
    held = await _held(lake, dataset)
    chosen = await _chosen(lake, held, RATE_HISTORY, text)
    now = now_ns()
    unanswered: list[Any] = []
    read = await _pages(lake.sources.list_rates, "rates", unanswered, subjects=_refs(chosen), valid_from_ns=now - 365 * DAY, valid_until_ns=now, **_named(dataset))
    rows = [_rate_row(each, chosen[0].label, dataset) for each in read]
    if rows:
        # One line: the first kind and tenor the series holds.
        first = min(rows, key=lambda row: (row["kind"], row["_months"]))
        rows = [row for row in rows if (row["kind"], row["tenor"]) == (first["kind"], first["tenor"])]
    if not rows:
        raise _empty_or_refused(dataset, "rates in the past year", chosen, unanswered)
    return sorted(rows, key=lambda row: row["_at"])


async def markets(lake: Lake, dataset: str, text: str | None) -> list[dict[str, Any]]:
    held = await _held(lake, dataset)
    chosen = await _chosen(lake, held, MARKETS, text)
    unanswered: list[Any] = []
    prices = await _pages(lake.sources.list_prices, "prices", unanswered, subjects=_refs(chosen), **_named(dataset))
    outcomes = (await lake.sources.list_outcomes(subjects=_refs(chosen))).outcomes
    labels = _labels(chosen)
    rows: dict[str, dict[str, Any]] = {}
    for price in sorted(prices, key=lambda each: each.meta.valid_from_ns):
        value, code = await _money(lake, price, "price")
        subject = _subject_of(price.meta)
        rows[subject] = {
            "contract": labels.get(subject, subject),
            "last_price": value,
            "probability_pct": value * 100 if value is not None else None,
            "currency": code,
            "time": moment(price.meta.valid_from_ns),
            "outcome": "",
            "dataset": dataset,
        }
    for outcome in outcomes:
        subject = _subject_of(outcome.meta)
        row = rows.setdefault(subject, {"contract": labels.get(subject, subject), "last_price": None, "probability_pct": None, "currency": "", "time": moment(outcome.meta.valid_from_ns), "outcome": "", "dataset": dataset})
        row["outcome"] = _enum(outcome, "determination") or _enum(outcome, "stage")
    if not rows:
        raise _empty_or_refused(dataset, "prices or outcomes", chosen, unanswered)
    return sorted(rows.values(), key=lambda row: row["contract"])


async def option_chain(lake: Lake, dataset: str, text: str | None) -> list[dict[str, Any]]:
    held = await _held(lake, dataset)
    chosen = await _chosen(lake, held, CHAIN, text)
    underlying = chosen[0]
    read = await lake.sources.list_expirations(underlying_id=underlying.instrument_id)
    unanswered: list[Any] = list(read.unanswered)
    dates = sorted(each.expiration_date for each in read.expirations if each.expiration_date)
    if not dates:
        raise _empty_or_refused(dataset, "option expirations", chosen, unanswered)
    nearest = dates[0]
    series = await _pages(
        lake.sources.list_series, "series", unanswered,
        subjects=_refs(chosen), expiration_from=nearest, expiration_to=nearest, **_named(dataset),
    )
    rows = []
    for each in series:
        fields = {field.path: field.value for field in each.fields}
        rows.append({
            "underlying": underlying.label,
            "expiration": fields.get("expiration_date", nearest),
            "put_or_call": fields.get("put_or_call", ""),
            "strike": fields.get("strike_price", ""),
            "series": each.instrument_id,
            "expirations": ", ".join(dates[:12]),
            "dataset": dataset,
        })
    if not rows:
        raise _empty_or_refused(dataset, f"option series expiring {nearest}", chosen, unanswered)
    return sorted(rows, key=lambda row: (row["put_or_call"], _decimal(row["strike"])))


def _decimal(text: str) -> Decimal:
    try:
        return Decimal(text)
    except Exception:
        return Decimal(0)


READS: dict[str, Callable[[Lake, str, str], Awaitable[list[dict[str, Any]]]]] = {
    LATEST.key: latest_prices,
    HISTORY.key: price_history,
    QUOTES.key: quotes,
    TRADES.key: recent_trades,
    RATES.key: rates,
    RATE_HISTORY.key: rate_history,
    MARKETS.key: markets,
    CHAIN.key: option_chain,
}


# The views.


def line_chart(points: list[tuple[str, float]], label: str, bands: list[list[float | None]] | None = None) -> str:
    """A line over its points, in the kit's colours, with no script."""
    width, height, pad = 420, 160, 28
    values = [value for _, value in points] + [v for band in bands or [] for v in band if v is not None]
    low, high = min(values), max(values)
    if high == low:
        high, low = high + 1, low - 1
    step = (width - 2 * pad) / max(1, len(points) - 1)

    def at(n: int, value: float) -> str:
        return f"{pad + n * step:.1f},{height - pad - (value - low) / (high - low) * (height - 2 * pad):.1f}"

    lines = []
    for band in bands or []:
        dots = [at(n, v) for n, v in enumerate(band) if v is not None]
        if len(dots) > 1:
            lines.append(f"<polyline points='{' '.join(dots)}' fill='none' stroke='var(--ink-faint)' stroke-dasharray='3 3'/>")
    lines.append(f"<polyline points='{' '.join(at(n, v) for n, (_, v) in enumerate(points))}' fill='none' stroke='var(--accent)' stroke-width='2'/>")
    first, last = points[0][0], points[-1][0]
    text = (
        f"<text x='0' y='12'>{html.escape(f'{high:g}')}</text>"
        f"<text x='0' y='{height - pad + 4}'>{html.escape(f'{low:g}')}</text>"
        f"<text x='{pad}' y='{height - 6}'>{html.escape(first)}</text>"
        f"<text x='{width - pad}' y='{height - 6}' text-anchor='end'>{html.escape(last)}</text>"
    )
    return (
        f"<svg role='img' aria-label='{html.escape(label)}' viewBox='0 0 {width} {height}' width='100%' "
        f"preserveAspectRatio='xMinYMin meet'>{''.join(lines)}{text}</svg>"
    )


def _f(value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


COLUMNS: dict[str, list[tuple[str, str]]] = {
    LATEST.key: [("instrument", "Instrument"), ("kind", "Kind"), ("price", "Price"), ("currency", "In"), ("confidence", "Confidence"), ("business_date", "Business date"), ("time", "Time")],
    HISTORY.key: [("business_date", "Business date"), ("time", "Time"), ("value", "Price"), ("currency", "In")],
    QUOTES.key: [("instrument", "Instrument"), ("bid", "Bid"), ("ask", "Ask"), ("spread", "Spread"), ("currency", "In"), ("time", "Time")],
    TRADES.key: [("instrument", "Instrument"), ("price", "Price"), ("currency", "In"), ("quantity", "Quantity"), ("aggressor", "Aggressor"), ("time", "Time")],
    RATES.key: [("series", "Series"), ("kind", "Kind"), ("tenor", "Tenor"), ("value", "Rate"), ("business_date", "Business date")],
    RATE_HISTORY.key: [("business_date", "Business date"), ("value", "Rate"), ("tenor", "Tenor")],
    MARKETS.key: [("contract", "Contract"), ("last_price", "Last price"), ("probability_pct", "Probability (%)"), ("outcome", "Outcome"), ("time", "Time")],
    CHAIN.key: [("expiration", "Expiration"), ("put_or_call", "Put or call"), ("strike", "Strike"), ("series", "Series")],
}


def chart_of(key: str, rows: list[dict[str, Any]]) -> str:
    """The chart a view draws above its rows, where it draws one."""
    if key == HISTORY.key:
        points = [(row["business_date"] or row["time"][:10], v) for row in rows if (v := _f(row["value"])) is not None]
        return line_chart(points, "Price history") if len(points) > 1 else ""
    if key == RATE_HISTORY.key:
        points = [(row["business_date"] or row["time"][:10], v) for row in rows if (v := _f(row["value"])) is not None]
        if len(points) < 2:
            return ""
        marks = sorted({p for row in rows for p in row["percentiles"]}, key=int)
        bands = [[_f(row["percentiles"].get(p)) for row in rows if _f(row["value"]) is not None] for p in (marks[:1] + marks[-1:] if len(marks) > 1 else marks)]
        return line_chart(points, "Rate history", bands)
    if key == RATES.key:
        curve = _curve(rows)
        points = [(row["tenor"], v) for row in curve if (v := _f(row["value"])) is not None]
        return line_chart(points, f"Curve: {curve[0]['series']}, {curve[0]['kind']}") if len(points) > 1 else ""
    return ""


def _curve(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The rates a Rates view draws as a curve, by tenor: the first series
    and kind holding three tenors or more; none where none does."""
    by: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        if row["tenor"]:
            by.setdefault((row["series"], row["kind"]), []).append(row)
    curves = [held for held in by.values() if len(held) >= 3]
    return sorted(curves[0], key=lambda row: row["_months"]) if curves else []


def one_series(key: str, rows: list[dict[str, Any]]) -> str:
    """For a Rates view whose rows are all of one series, what names it once
    above them: the series, and the kind its curve draws where it draws one;
    empty otherwise, each row naming its own."""
    if key != RATES.key or len({row["series"] for row in rows}) != 1:
        return ""
    curve = _curve(rows)
    kind = f"; curve: {curve[0]['kind']}" if len(curve) > 1 and curve[0]["kind"] else ""
    return f"{rows[0]['series']}{kind}"


def _clock(row: dict[str, Any]) -> dict[str, Any]:
    """A row's time as a clock, after its day where that is not its business
    date."""
    day, _, clock = str(row.get("time", "")).partition("T")
    if not clock:
        return row
    return {**row, "time": clock if day == row.get("business_date") else f"{day} {clock}"}


def shown(key: str, rows: list[dict[str, Any]]) -> tuple[list[tuple[str, str]], list[dict[str, Any]]]:
    columns = COLUMNS[key]
    rows = [_clock(row) for row in rows]
    if key == RATE_HISTORY.key:
        marks = sorted({p for row in rows for p in row["percentiles"]}, key=int)
        columns = columns + [(f"p{p}", f"P{p}") for p in marks]
        rows = [{**row, **{f"p{p}": v for p, v in row["percentiles"].items()}} for row in rows]
    if key in (HISTORY.key, RATE_HISTORY.key):
        rows = list(reversed(rows))[:30]
    return columns, rows


def plain(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The rows as the widget answers them raw: no private keys."""
    out = []
    for row in rows:
        clean = {key: value for key, value in row.items() if not key.startswith("_")}
        if "percentiles" in clean:
            clean["percentiles"] = {p: float(v) for p, v in clean["percentiles"].items()}
        out.append(clean)
    return out
