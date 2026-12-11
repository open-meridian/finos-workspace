"""Workspace's widget backends, one connection a folder, answered in process.

Workspace asks each connection for its `widgets.json` and `apps.json`, and
each widget for its data, through `/app/data-connectors/api-source/{id}/request`.
Here every connection is the lake, through the plugin's sidecar: no request
leaves the process. No connection's address names a host that resolves
(`.invalid`), so a browser that tried to call one directly would reach
nothing; the Content-Security-Policy refuses it first.

The Widgets Library shows one folder a connection, and the Apps page one app
a connection:

- one connection for each data plugin with a dataset the lake lists for this
  plugin and entitles it to, named by its vendor, served by `signal`. There
  each market-data widget reads one dataset, by name, and says which; none
  blends datasets. A source that stops being listed or entitled drops its
  connection at the next listing, and a newly listed one appears.
- the Open Meridian connection: the deployment's own reads, served by
  `reporting` (the latest reference rates, read at the deployment's source
  priority, each naming the dataset the lake read it from, and the
  instrument lookup in the master),
  and the reads across sources, served by `signal` (the comparison of each
  pair two or more sources quote). The folder a widget is in does not decide
  its role: a widget that reads a source by name is `signal`'s.

The widgets are Workspace's built-in `html` type, drawn here with no script
(ALLOW_HTML_JS_EXECUTION is off), each also answering its rows (`raw=true`)
so the rows button shows what the view shows. Field names describe
themselves, numbers are numbers and times are ISO 8601.
"""

from __future__ import annotations

import base64
import html
import json
import math
import re
import statistics
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from decimal import Context, Decimal
from pathlib import Path
from typing import Any

import meridian
from meridian.v1 import sidecar_pb2
from urllib.parse import parse_qs, quote, unquote, urlsplit

from . import source_widgets
from .lake import HoldsNoRate, Lake, Rate, Refused, Source, Unanswered, now_ns

#: The Open Meridian connection, as Workspace lists it: the deployment's
#: own reads, and the reads across sources.
SOURCE_ID = "open-meridian-lake"
SOURCE_NAME = "Open Meridian"
SOURCE_URL = "http://lake.meridian.invalid"

#: The folder of the Open Meridian connection's widgets.
CATEGORY = "Open Meridian"

#: How a source's connection is named: its id begins so, and its address is
#: a host under SOURCE_DOMAIN, which never resolves.
SOURCE_PREFIX = "source-"
SOURCE_DOMAIN = "source.meridian.invalid"

#: The role each group of widgets is served by.
MASTERED = "reporting"
BY_SOURCE = "signal"

#: The levels a widget is served under: Open and View.
SERVED = frozenset({sidecar_pb2.ACCESS_LEVEL_WRITE, sidecar_pb2.ACCESS_LEVEL_READ})

LOOKUP_PARAM = {
    "paramName": "query",
    "type": "text",
    "label": "Identifier",
    "description": "An ISO 4217 code or a pair of them (EUR/USD), a FIGI, an ISIN, a ticker, or an instrument's ID",
    "value": "EUR/USD",
}

LOOKUP: dict[str, Any] = {
    "name": "Instrument lookup",
    "description": "The deployment's master records for an identifier: an ISO 4217 code or a pair, a FIGI, an ISIN, a ticker or an instrument's ID",
    "category": CATEGORY,
    "subCategory": "Master",
    "type": "html",
    "endpoint": "instrument_lookup",
    "gridData": {"w": 20, "h": 10},
    "source": "The deployment's master",
    "raw": True,
    "params": [LOOKUP_PARAM],
}

COMPARISON: dict[str, Any] = {
    "name": "FX reference rates compared across sources",
    "description": "For each pair two or more sources quote: each source's latest rate with its time, the highest and the lowest, the spread between them in basis points of the median, and the median",
    "category": CATEGORY,
    "subCategory": "FX",
    "type": "html",
    "endpoint": "fx_comparison",
    "gridData": {"w": 20, "h": 14},
    "source": "Each source, by name",
    "raw": True,
}

#: The app each connection's dashboard is built in: its fields and its tab.
APP = json.loads((Path(__file__).parent / "apps.json").read_text())[0]


def _slug(text: str) -> str:
    return re.sub(r"[^0-9a-z]+", "_", text.lower()).strip("_")


def _rates_widgets(group: str, dataset: str) -> dict[str, dict[str, Any]]:
    """The rates table and chart reading one dataset by name, or, with none,
    the two reading at the deployment's source priority."""
    of = f" from {dataset}" if dataset else ", from the deployment's default sources"
    key = f"__{_slug(dataset)}" if dataset else ""
    path = f"/{quote(dataset, safe='')}" if dataset else ""
    named = f": {dataset}" if dataset else ""
    return {
        f"fx_rates_table{key}": {
            "name": f"Latest FX reference rates{named}",
            "description": f"The latest reference rate of the euro in each currency{of}, with its business date, its time and the dataset it was read from",
            "category": group,
            "subCategory": "FX",
            "type": "html",
            "endpoint": f"fx_rates_table{path}",
            "gridData": {"w": 20, "h": 14},
            "source": dataset or "The deployment's default sources",
            "raw": True,
        },
        f"fx_rates_chart{key}": {
            "name": f"FX reference rates, chart{named}",
            "description": f"The latest reference rates of the euro{of} as bars, each against the currency it is quoted in, with the business date",
            "category": group,
            "subCategory": "FX",
            "type": "html",
            "endpoint": f"fx_rates_chart{path}",
            "gridData": {"w": 20, "h": 14},
            "source": dataset or "The deployment's default sources",
            "raw": True,
        },
    }


def serves(caller: meridian.Caller, role: str) -> bool:
    """Whether a widget of `role` is served to the caller: a level on that
    role under Open or View."""
    return caller.level_for(role) in SERVED


#: An instance its own host name already: its address is the instance.
_PLAIN = re.compile(r"[0-9a-z]+(?:-[0-9a-z]+)*")


def _host(instance: str) -> str:
    """The host of an instance's address, one to one with the instance: the
    instance itself where it is a host name already, else its name folded to
    a host name, then `--` and the whole instance in base 32, which no plain
    instance holds; a label past 63 characters goes on in the next."""
    if not instance:
        return "source"
    if _PLAIN.fullmatch(instance):
        return instance
    folded = re.sub(r"[^0-9a-z]+", "-", instance.lower()).strip("-")[:20].rstrip("-") or "source"
    code = base64.b32encode(instance.encode()).decode().rstrip("=").lower()
    label = f"{folded}--{code}"
    return ".".join(label[at:at + 63] for at in range(0, len(label), 63))


@dataclass(frozen=True)
class Connection:
    """One connection Workspace lists, and the folder and app it holds: a
    source's, or, with no source, the Open Meridian one."""

    id: str
    name: str
    url: str
    source: Source | None = None

    def listing(self) -> dict[str, Any]:
        """The connection as `/app/data-connectors/api-source` lists it."""
        return {
            "id": self.id,
            "uuid": self.id,
            "name": self.name,
            "url": self.url,
            "endpointHeaders": [],
            "isEntityBackend": True,
            "hasApiKey": False,
            "mcpServers": [],
        }


OPEN_MERIDIAN = Connection(SOURCE_ID, SOURCE_NAME, SOURCE_URL)


def source_connection(source: Source) -> Connection:
    host = _host(source.instance)
    return Connection(f"{SOURCE_PREFIX}{host}", source.name, f"http://{host}.{SOURCE_DOMAIN}", source)


def _source_widgets(source: Source) -> dict[str, dict[str, Any]]:
    """A source's folder: three or four widgets, chosen by the data types its
    datasets declare, each reading one dataset of the source by name."""
    return source_widgets.descriptors(source)


#: Dataset ages, across sources: one widget in the Open Meridian folder.
AGES = {
    "name": "Dataset ages",
    "description": "Each dataset this workspace may read, across sources: whether it is entitled, when its source was last heard and how long ago",
    "category": CATEGORY,
    "subCategory": "Data",
    "type": "html",
    "endpoint": "dataset_ages",
    "gridData": {"w": 40, "h": 12},
    "source": "Open Meridian",
    "raw": True,
    "params": [
        {
            "paramName": "source",
            "type": "text",
            "label": "Source",
            "description": "A source's name or instance; empty for every source",
            "value": "",
        }
    ],
}


def _open_meridian_widgets(by_source: bool, mastered: bool) -> dict[str, dict[str, Any]]:
    """The Open Meridian folder: the deployment's own reads where the caller
    holds a level on `reporting`, the comparison where they hold one on
    `signal`."""
    out: dict[str, dict[str, Any]] = {}
    if mastered:
        out.update(_rates_widgets(CATEGORY, ""))
        out["instrument_lookup"] = LOOKUP
    if by_source:
        out["fx_comparison"] = COMPARISON
        out["dataset_ages"] = AGES
    return out


def widgets_of(connection: Connection, caller: meridian.Caller | None = None) -> dict[str, dict[str, Any]]:
    """A connection's `widgets.json`: those served to the caller, or, with
    no caller, every one it holds."""
    by_source = caller is None or serves(caller, BY_SOURCE)
    mastered = caller is None or serves(caller, MASTERED)
    if connection.source is not None:
        return _source_widgets(connection.source) if by_source else {}
    return _open_meridian_widgets(by_source, mastered)


def starter(connection: Connection, widgets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """A connection's `apps.json`: its one app, named by its folder, every
    widget served on its one tab, two to a row, in the folder's order; none
    where nothing is served."""
    if not widgets:
        return []
    layout = []
    x = y = height = 0
    for key, widget in widgets.items():
        w, h = widget["gridData"]["w"], widget["gridData"]["h"]
        if x + w > 40:
            x, y, height = 0, y + height, 0
        layout.append({"i": key, "x": x, "y": y, "w": w, "h": h})
        x, height = x + w, max(height, h)
    tab = next(iter(APP["tabs"]))
    if connection.source is None:
        about = APP["description"]
    else:
        about = source_widgets.about(connection.source)
    return [
        {**APP, "name": connection.name, "description": about,
         "tabs": {tab: {**APP["tabs"][tab], "layout": layout}}}
    ]


async def _listing(lake: Lake, caller: meridian.Caller) -> tuple[list[Connection], Refused | None]:
    """The connections listed to the caller now, and why the sources' are
    missing where the lake did not list them."""
    out: list[Connection] = []
    refused: Refused | None = None
    by_source = serves(caller, BY_SOURCE)
    if by_source:
        try:
            sources = await lake.sources.sources()
        except Refused as why:
            sources, refused = [], why
        # A source the plugin is entitled to none of the datasets of has no
        # connection: it is dropped at the next listing.
        out += [source_connection(each) for each in sources if any(d.entitled for d in each.datasets)]
    if by_source or serves(caller, MASTERED):
        out.append(OPEN_MERIDIAN)
    return out, refused


async def connections(lake: Lake, caller: meridian.Caller) -> list[Connection]:
    """The connections listed to the caller: each source's whose datasets the
    lake lists now, where they hold a level on `signal`, in the sources'
    order; then the Open Meridian one, where they hold a level on either
    role. With the lake not answering, no source's."""
    listed, _ = await _listing(lake, caller)
    return listed


#: The kit, as the dashboard serves it on the plugin's own host: the widget's
#: view is drawn in the person's theme with the kit's tokens.
KIT = "/.meridian/ui/0.16.0/"


def _page(theme: str, body: str) -> str:
    mode = "light" if theme == "light" else "dark"
    return (
        f"<!doctype html><html data-om-mode='{mode}'><head><meta charset='utf-8'>"
        f"<link rel='stylesheet' href='{KIT}meridian.css'><style>"
        "body{margin:0;padding:8px;background:var(--card);color:var(--ink)}"
        ".scroll{overflow-x:auto}table{border-collapse:collapse;width:100%}"
        "th,td{padding:4px 6px;border-bottom:1px solid var(--line);"
        "text-align:left;white-space:nowrap}th{color:var(--ink-soft)}td.n{text-align:right;"
        "font-variant-numeric:tabular-nums}p{margin:4px 0}.muted{color:var(--ink-soft)}"
        ".refused{color:var(--warn-ink)}svg text{fill:var(--ink);font-size:11px}"
        "</style></head><body>" + body + "</body></html>"
    )


def _table(columns: list[tuple[str, str]], rows: list[dict[str, Any]]) -> str:
    head = "".join(f"<th>{html.escape(label)}</th>" for _, label in columns)
    lines = []
    for row in rows:
        cells = []
        for key, _ in columns:
            value = row.get(key)
            number = isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)
            text = "" if value is None else str(value)
            cells.append(f"<td{' class=n' if number else ''}>{html.escape(text)}</td>")
        lines.append("<tr>" + "".join(cells) + "</tr>")
    return f"<div class='scroll'><table><thead><tr>{head}</tr></thead><tbody>{''.join(lines)}</tbody></table></div>"


def _refused(theme: str, why: str, said: str = "Refused") -> str:
    return _page(theme, f"<p class='refused' data-refused>{html.escape(said)}: {html.escape(why)}</p>")


def _empty(theme: str, what: str) -> str:
    return _page(theme, f"<p class='muted' data-empty>{html.escape(what)}</p>")


def _declined(query: dict[str, str], why: Refused) -> tuple[int, str, bytes]:
    """A refusal: its words in the view, in a line, and as the rows' error.
    The lake not answering is an error in the view too, a 503 the front end
    asks again: a page saying so would be kept as the widget's data for its
    stale time, long after the lake answers."""
    if query.get("raw") == "true" or isinstance(why, Unanswered):
        status = 403 if type(why) is Refused else 503
        return status, "application/json", json.dumps({"detail": f"{why.said}: {why}"}).encode()
    return _html(_refused(query.get("theme", "dark"), str(why), why.said))


def _json(rows: Any) -> tuple[int, str, bytes]:
    def plain(value: Any) -> Any:
        return float(value) if isinstance(value, Decimal) else value

    data = [{key: plain(value) for key, value in row.items()} for row in rows]
    return 200, "application/json", json.dumps(data).encode()


def _html(text: str) -> tuple[int, str, bytes]:
    return 200, "text/html; charset=utf-8", text.encode()


async def _read_rates(lake: Lake, dataset: str) -> list[Rate]:
    """One dataset's rates, by name; with none named, the deployment's, at
    its source priority."""
    if dataset:
        return await lake.sources.rates_of(dataset)
    return await lake.rates()


def _clock(moment: str, date: str = "") -> str:
    """An ISO 8601 time shown beside a date column: `HH:MM:SSZ` where its day
    is that date, the day too where it is not."""
    day, _, clock = moment.partition("T")
    if not clock:
        return moment
    return clock if day == date else f"{day} {clock}"


async def _read_from(lake: Lake, dataset: str) -> str:
    """What the rates were read from, in words: the dataset named, or the
    deployment's sources and the order the lake took them in. With no source
    priority set, a default read takes the datasets in the order listed."""
    if dataset:
        return f"from {dataset}"
    ordered = await lake.priority_set()
    if ordered is None:
        return "the deployment's sources"
    if ordered:
        return "the deployment's sources, by priority"
    return "the deployment's sources, in the order the lake lists them: no source priority is set"


def _said_from(read_from: str) -> str:
    return f"<p class='muted' data-source>{html.escape(read_from[0].upper() + read_from[1:])}</p>"


def _from(dataset: str) -> str:
    return _said_from(f"from {dataset}")


async def fx_rates_table(lake: Lake, query: dict[str, str], dataset: str = "") -> tuple[int, str, bytes]:
    theme = query.get("theme", "dark")
    try:
        rates = await _read_rates(lake, dataset)
    except Refused as why:
        return _declined(query, why)
    rows = [asdict(rate) for rate in rates]
    if query.get("raw") == "true":
        return _json(rows)
    if not rows:
        return _html(_empty(theme, f"{dataset or 'The lake'} holds no reference rate yet."))
    shown = [{**row, "time": _clock(row["valid_from"], row["business_date"])} for row in rows]
    columns = [
        ("pair", "Pair"),
        ("rate", "Rate"),
        ("business_date", "Business date"),
        ("time", "Time"),
        ("dataset", "Source"),
    ]
    return _html(_page(theme, _said_from(await _read_from(lake, dataset)) + _table(columns, shown)))


async def fx_rates_chart(lake: Lake, query: dict[str, str], dataset: str = "") -> tuple[int, str, bytes]:
    theme = query.get("theme", "dark")
    try:
        rates = await _read_rates(lake, dataset)
    except Refused as why:
        return _declined(query, why)
    rows = [asdict(rate) for rate in rates]
    if query.get("raw") == "true":
        return _json(rows)
    if not rows:
        return _html(_empty(theme, f"{dataset or 'The lake'} holds no reference rate yet."))
    # One bar a currency, on a log scale: the rates run from under one to
    # thousands, so a linear axis would show one bar.
    width, row_height, label, gap = 420, 18, 70, 4
    logs = [math.log10(float(rate.rate)) for rate in rates]
    low, high = min(min(logs), 0.0) - 0.2, max(logs) + 0.2
    bars = []
    for n, (rate, value) in enumerate(zip(rates, logs, strict=True)):
        y = n * (row_height + gap)
        length = max(2.0, (value - low) / (high - low) * (width - label - 80))
        bars.append(
            f"<text x='0' y='{y + 13}'>{html.escape(rate.pair)}</text>"
            f"<rect x='{label}' y='{y}' width='{length:.1f}' height='{row_height}' fill='var(--accent)'/>"
            f"<text x='{label + length + 4:.1f}' y='{y + 13}'>{html.escape(str(rate.rate))}</text>"
        )
    height = len(rates) * (row_height + gap)
    dates = sorted({rate.business_date for rate in rates})
    read_from = await _read_from(lake, dataset)
    caption = (
        f"<p class='muted' data-source>Business date {html.escape(', '.join(dates))} · "
        f"{html.escape(read_from)} · log scale</p>"
    )
    svg = (
        f"<svg role='img' aria-label='Reference rates of the euro' viewBox='0 0 {width} {height}' "
        f"width='100%' preserveAspectRatio='xMinYMin meet'>{''.join(bars)}</svg>"
    )
    return _html(_page(theme, caption + svg))


async def dataset_ages(lake: Lake, query: dict[str, str], _: str = "") -> tuple[int, str, bytes]:
    """Each dataset this workspace may read, across sources, or only those
    of the source the `source` parameter names."""
    theme = query.get("theme", "dark")
    try:
        ages = await lake.sources.ages(now_ns(), "")
    except Refused as why:
        return _declined(query, why)
    wanted = query.get("source", "").strip().lower()
    if wanted:
        ages = [age for age in ages if wanted in (age.instance.lower(), age.vendor.lower()) or wanted in age.vendor.lower()]
    rows = [asdict(age) for age in ages]
    if query.get("raw") == "true":
        return _json(rows)
    if not rows and wanted:
        return _html(_empty(theme, f"This workspace may read no dataset of a source named {query['source'].strip()}."))
    if not rows:
        return _html(_empty(theme, "This workspace is not entitled to any dataset yet."))
    shown = [
        {
            **row,
            "entitled": "Entitled" if row["entitled"] else "Not entitled",
            "heard_on": row["alive_at"].partition("T")[0] or "No liveness recorded",
            "heard_at": row["alive_at"].partition("T")[2],
        }
        for row in rows
    ]
    columns = [
        ("vendor", "Source"),
        ("dataset", "Dataset"),
        ("entitled", "Entitlement"),
        ("heard_on", "Last heard"),
        ("heard_at", "Time"),
        ("age_seconds", "Age (s)"),
        ("stale_after_seconds", "Stale after (s)"),
        ("valid_rows", "Valid rows"),
    ]
    return _html(_page(theme, _table(columns, shown)))


@dataclass(frozen=True)
class Compared:
    """One source's latest rate of a pair two or more sources quote, beside
    the pair's highest, lowest, median and spread across them."""

    pair: str
    dataset: str
    #: The source's vendor.
    source: str
    rate: Decimal
    #: The pair as the source quotes it, and whether it was inverted here.
    quoted: str
    business_date: str
    valid_from: str
    time: str
    sources: int
    highest: Decimal
    lowest: Decimal
    median: Decimal
    spread_bp: Decimal | None


#: An inverted rate's significant digits.
INVERTED = Context(prec=10)


def compare(rates: list[Rate], vendors: dict[str, str] | None = None) -> list[Compared]:
    """Each pair two or more datasets quote, each dataset's rate beside the
    pair's highest, lowest, median and their spread in basis points of the
    median. A pair is shown as most of them quote it; a rate quoted the other
    way round is inverted and says so. A pair one dataset quotes is left
    out."""
    vendors = vendors or {}
    groups: dict[frozenset[str], list[Rate]] = {}
    for rate in rates:
        base, _, against = rate.pair.partition("/")
        groups.setdefault(frozenset((base, against)), []).append(rate)
    out: list[Compared] = []
    for held in groups.values():
        if len({rate.dataset for rate in held}) < 2:
            continue
        quoted = [rate.pair for rate in held]
        shown = max(dict.fromkeys(quoted), key=quoted.count)
        values = []
        for rate in held:
            if rate.pair == shown:
                values.append((rate, rate.rate, rate.pair))
            else:
                values.append((rate, INVERTED.divide(Decimal(1), rate.rate), f"{rate.pair}, inverted"))
        numbers = [value for _, value, _ in values]
        high, low = max(numbers), min(numbers)
        median = statistics.median(numbers)
        spread = ((high - low) / median * 10_000).quantize(Decimal("0.01")) if median else None
        for rate, value, as_quoted in values:
            out.append(
                Compared(
                    pair=shown, dataset=rate.dataset, source=vendors.get(rate.dataset, rate.dataset),
                    rate=value, quoted=as_quoted, business_date=rate.business_date,
                    valid_from=rate.valid_from, time=_clock(rate.valid_from, rate.business_date),
                    sources=len(values), highest=high, lowest=low, median=median, spread_bp=spread,
                )
            )
    return sorted(out, key=lambda each: (each.pair, each.dataset))


async def read_comparison(lake: Lake) -> tuple[list[Compared], list[str]]:
    """The comparison of every dataset priced by a source the lake lists,
    each read by name, and each dataset not read with why. A dataset that
    holds no rate of the euro is no source of the comparison: left out."""
    sources = await lake.sources.sources()
    rates: list[Rate] = []
    vendors: dict[str, str] = {}
    not_read: list[str] = []
    for source in sources:
        for each in source.priced:
            if not each.entitled:
                continue
            vendors[each.dataset] = source.name
            try:
                rates += await lake.sources.rates_of(each.dataset)
            except HoldsNoRate:
                continue
            except Refused as why:
                not_read.append(f"{each.dataset}: {why}")
    return compare(rates, vendors), not_read


async def fx_comparison(lake: Lake, query: dict[str, str], _: str = "") -> tuple[int, str, bytes]:
    theme = query.get("theme", "dark")
    try:
        compared, not_read = await read_comparison(lake)
    except Refused as why:
        return _declined(query, why)
    rows = [asdict(each) for each in compared]
    if query.get("raw") == "true":
        return _json(rows)
    missed = "".join(f"<p class='muted' data-not-read>Not read: {html.escape(each)}</p>" for each in not_read)
    if not rows:
        return _html(_page(theme, "<p class='muted' data-empty>No pair is quoted by two or more sources yet.</p>" + missed))
    pairs = list({row["pair"]: row for row in rows}.values())
    summary = [
        ("pair", "Pair"),
        ("sources", "Sources"),
        ("highest", "Highest"),
        ("lowest", "Lowest"),
        ("spread_bp", "Spread (bp)"),
        ("median", "Median"),
    ]
    each = [
        ("pair", "Pair"),
        ("source", "Source"),
        ("dataset", "Dataset"),
        ("rate", "Rate"),
        ("quoted", "As quoted"),
        ("business_date", "Business date"),
        ("time", "Time"),
    ]
    said = (
        "<p class='muted' data-source>Each pair two or more sources quote, each read by name; "
        "a rate quoted the other way round is inverted and says so. "
        "Spread (bp) is the spread between the highest and the lowest rate, in basis points of the median.</p>"
    )
    return _html(_page(theme, said + _table(summary, pairs) + _table(each, rows) + missed))


async def instrument_lookup(lake: Lake, query: dict[str, str], _: str = "") -> tuple[int, str, bytes]:
    theme = query.get("theme", "dark")
    asked = query.get("query", "")
    try:
        found = await lake.lookup(asked)
    except Refused as why:
        return _declined(query, why)
    rows = [{**asdict(each), "identifiers": ", ".join(each.identifiers)} for each in found]
    if query.get("raw") == "true":
        return _json(rows)
    if not rows:
        return _html(_empty(theme, f"The master holds no instrument for {asked!r}."))
    columns = [
        ("asked", "Asked"),
        ("instrument_id", "Instrument"),
        ("description", "Description"),
        ("asset_class", "Asset class"),
        ("currency", "Currency"),
        ("identifiers", "Identifiers"),
    ]
    return _html(_page(theme, _table(columns, rows)))


def _source_view(key: str) -> Callable[[Lake, dict[str, str], str], Awaitable[tuple[int, str, bytes]]]:
    """One kind of source widget: its read of the one dataset it names, as a
    chart where it draws one and a table; a line where the dataset holds
    nothing for what was asked."""

    async def view(lake: Lake, query: dict[str, str], dataset: str = "") -> tuple[int, str, bytes]:
        theme = query.get("theme", "dark")
        try:
            rows = await source_widgets.READS[key](lake, dataset, query.get("instruments"))
        except Refused as why:
            return _declined(query, why)
        except source_widgets.Empty as note:
            if query.get("raw") == "true":
                return _json([])
            return _html(_empty(theme, str(note)))
        if query.get("raw") == "true":
            return _json(source_widgets.plain(rows))
        columns, table = source_widgets.shown(key, rows)
        chart = source_widgets.chart_of(key, rows)
        # Rates of one series name it once, above the chart, not in a column.
        named = source_widgets.one_series(key, rows)
        if named:
            columns = [each for each in columns if each[0] != "series"]
            chart = f"<p class='muted' data-series>{html.escape(named)}</p>{chart}"
        return _html(_page(theme, f"{chart}{_table(columns, table)}{_from(dataset)}"))

    return view


Endpoint = Callable[[Lake, dict[str, str], str], Awaitable[tuple[int, str, bytes]]]

ENDPOINTS: dict[str, Endpoint] = {
    "fx_rates_table": fx_rates_table,
    "fx_rates_chart": fx_rates_chart,
    "dataset_ages": dataset_ages,
    "instrument_lookup": instrument_lookup,
    "fx_comparison": fx_comparison,
    **{key: _source_view(key) for key in source_widgets.KINDS},
}


def _role_of(name: str, which: str) -> str:
    """The role a widget is served by: a widget reading a source by name (a
    dataset's rates, a source's dataset ages, the comparison) by signal,
    whichever folder it is in; the deployment's own by reporting."""
    if name in ("dataset_ages", "fx_comparison") or name in source_widgets.KINDS or (name.startswith("fx_rates_") and which):
        return BY_SOURCE
    return MASTERED


def _refused_json(detail: str, status: int = 403) -> tuple[int, str, bytes]:
    return status, "application/json", json.dumps({"detail": detail}).encode()


def _not_served(role: str) -> tuple[int, str, bytes]:
    return _refused_json(f"This widget is served to whoever holds read or write on this plugin's {role} role.")


async def request(lake: Lake, caller: meridian.Caller, connection_id: str, url: str) -> tuple[int, str, bytes]:
    """A widget request to one connection, by the URL the front end built:
    only that connection's own widgets, at its own address."""
    parts = urlsplit(url)
    query = {key: values[-1] for key, values in parse_qs(parts.query).items()}
    listed, refused = await _listing(lake, caller)
    connection = next((each for each in listed if each.id == connection_id), None)
    if connection is None:
        if connection_id.startswith(SOURCE_PREFIX):
            if not serves(caller, BY_SOURCE):
                return _not_served(BY_SOURCE)
            if refused is not None:
                return _declined(query, refused)
        return _refused_json(f"No connection {connection_id} is listed to you here.")
    if f"{parts.scheme}://{parts.netloc}" != connection.url:
        return _refused_json(f"This connection reads only {connection.url}.")
    path = parts.path.strip("/")
    if path == "widgets.json":
        return 200, "application/json", json.dumps(widgets_of(connection, caller)).encode()
    if path == "apps.json":
        return 200, "application/json", json.dumps(starter(connection, widgets_of(connection, caller))).encode()
    name, _, which = path.partition("/")
    endpoint = ENDPOINTS.get(name)
    if endpoint is None or "/" in which:
        return _refused_json("No such widget.", 404)
    held = {unquote(each["endpoint"]) for each in widgets_of(connection).values()}
    if unquote(path) not in held:
        return _refused_json(f"This widget is not in the {connection.name} folder.")
    role = _role_of(name, which)
    if not serves(caller, role):
        return _not_served(role)
    return await endpoint(lake, query, unquote(which))
