"""The one built-in connection: Workspace's widget backend, answered in process.

Workspace asks a connection for its `widgets.json` and `apps.json`, and each
widget for its data, through `/app/data-connectors/api-source/{id}/request`.
Here that connection is the lake, through the plugin's sidecar: no request
leaves the process. The connection's address names no host that resolves
(`.invalid`), so a browser that tried to call it directly would reach
nothing; the Content-Security-Policy refuses it first.

The widgets come in groups, each served by one of the plugin's two roles to
whoever holds a level on it:

- `signal`: one group for each data plugin with a dataset the lake lists for
  this plugin, named by its vendor. There each market-data widget reads one
  dataset, by name, and says which; none blends datasets.
- `reporting`: the Open Meridian group, the deployment's own view. The
  latest reference rates, read at the deployment's source priority and
  naming no source, and the instrument lookup in the master.

The widgets are Workspace's built-in `html` type, drawn here with no script
(ALLOW_HTML_JS_EXECUTION is off), each also answering its rows (`raw=true`)
so the rows button shows what the view shows. Field names describe
themselves, numbers are numbers and times are ISO 8601.
"""

from __future__ import annotations

import html
import json
import math
import re
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from typing import Any

import meridian
from meridian.v1 import sidecar_pb2
from urllib.parse import parse_qs, quote, unquote, urlsplit

from .lake import Lake, Rate, Refused, Source, now_ns

#: The connection, as Workspace lists it.
SOURCE_ID = "open-meridian-lake"
SOURCE_NAME = "Open Meridian lake"
SOURCE_URL = "http://lake.meridian.invalid"

#: The group of the deployment's own view: the mastered reads.
CATEGORY = "Open Meridian"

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

#: The app the starter dashboard is built in: its name and its tab.
APP = json.loads((Path(__file__).parent / "apps.json").read_text())[0]


def _slug(text: str) -> str:
    return re.sub(r"[^0-9a-z]+", "_", text.lower()).strip("_")


def _rates_widgets(group: str, dataset: str) -> dict[str, dict[str, Any]]:
    """The rates table and chart reading one dataset by name, or, with none,
    the two reading at the deployment's source priority."""
    of = f" from {dataset}" if dataset else ", from the deployment's sources by their priority"
    key = f"__{_slug(dataset)}" if dataset else ""
    path = f"/{quote(dataset, safe='')}" if dataset else ""
    named = f": {dataset}" if dataset else ""
    return {
        f"fx_rates_table{key}": {
            "name": f"Latest FX reference rates{named}",
            "description": f"The latest reference rate of the euro in each currency{of}, with its business date and its time",
            "category": group,
            "subCategory": "FX",
            "type": "html",
            "endpoint": f"fx_rates_table{path}",
            "gridData": {"w": 20, "h": 14},
            "source": dataset or "The deployment's sources, by priority",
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
            "source": dataset or "The deployment's sources, by priority",
            "raw": True,
        },
    }


def serves(caller: meridian.Caller, role: str) -> bool:
    """Whether a widget of `role` is served to the caller: a level on that
    role under Open or View."""
    return caller.level_for(role) in SERVED


def catalogue(sources: list[Source], by_source: bool = True, mastered: bool = True) -> dict[str, dict[str, Any]]:
    """`widgets.json`: each source's group, in the sources' order, where the
    caller holds a level on `signal`; then the Open Meridian group's, where
    they hold one on `reporting`."""
    out: dict[str, dict[str, Any]] = {}
    for source in sources if by_source else []:
        for each in source.priced:
            out.update(_rates_widgets(source.name, each.dataset))
        out[f"dataset_ages__{_slug(source.instance)}"] = {
            "name": f"Dataset ages: {source.name}",
            "description": f"Each dataset of {source.name}'s that this workspace may read: whether it is entitled, when its source was last heard and how long ago",
            "category": source.name,
            "subCategory": "Data",
            "type": "html",
            "endpoint": f"dataset_ages/{quote(source.instance, safe='')}",
            "gridData": {"w": 20, "h": 10},
            "source": source.name,
            "raw": True,
        }
    if mastered:
        out.update(_rates_widgets(CATEGORY, ""))
        out["instrument_lookup"] = LOOKUP
    return out


def starter(widgets: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """`apps.json`: the starter dashboard, every widget of the catalogue on
    its one tab, two to a row, in the catalogue's order."""
    layout = []
    x = y = height = 0
    for key, widget in widgets.items():
        w, h = widget["gridData"]["w"], widget["gridData"]["h"]
        if x + w > 40:
            x, y, height = 0, y + height, 0
        layout.append({"i": key, "x": x, "y": y, "w": w, "h": h})
        x, height = x + w, max(height, h)
    tab = next(iter(APP["tabs"]))
    return [{**APP, "tabs": {tab: {**APP["tabs"][tab], "layout": layout}}}]


async def offered(lake: Lake, caller: meridian.Caller) -> dict[str, dict[str, Any]]:
    """The catalogue served to the caller, for the sources the lake lists
    now; with the lake not answering, no source's group."""
    by_source = serves(caller, BY_SOURCE)
    sources: list[Source] = []
    if by_source:
        try:
            sources = await lake.sources.sources()
        except Refused:
            sources = []
    return catalogue(sources, by_source, serves(caller, MASTERED))


#: The kit, as the dashboard serves it on the plugin's own host: the widget's
#: view is drawn in the person's theme with the kit's tokens.
KIT = "/.meridian/ui/0.16.0/"


def _page(theme: str, body: str) -> str:
    mode = "light" if theme == "light" else "dark"
    return (
        f"<!doctype html><html data-om-mode='{mode}'><head><meta charset='utf-8'>"
        f"<link rel='stylesheet' href='{KIT}meridian.css'><style>"
        "body{margin:0;padding:8px;background:var(--card);color:var(--ink)}"
        "table{border-collapse:collapse;width:100%}th,td{padding:4px 6px;border-bottom:1px solid var(--line);"
        "text-align:left;overflow-wrap:anywhere}th{color:var(--ink-soft)}td.n{text-align:right;"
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
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(lines)}</tbody></table>"


def _refused(theme: str, why: str, said: str = "Refused") -> str:
    return _page(theme, f"<p class='refused' data-refused>{html.escape(said)}: {html.escape(why)}</p>")


def _empty(theme: str, what: str) -> str:
    return _page(theme, f"<p class='muted' data-empty>{html.escape(what)}</p>")


def _declined(query: dict[str, str], why: Refused) -> tuple[int, str, bytes]:
    """A refusal, or the lake not answering: its words in the view, in a
    line, and as the rows' error."""
    if query.get("raw") == "true":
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


def _from(dataset: str) -> str:
    if not dataset:
        return "<p class='muted' data-source>The deployment's sources, by priority</p>"
    return f"<p class='muted' data-source>From {html.escape(dataset)}</p>"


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
    columns = [
        ("pair", "Pair"),
        ("rate", "Rate"),
        ("business_date", "Business date"),
        ("valid_from", "Time"),
    ]
    if dataset:
        columns.append(("dataset", "Source"))
    return _html(_page(theme, _from(dataset) + _table(columns, rows)))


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
    read_from = f"from {dataset}" if dataset else "the deployment's sources, by priority"
    caption = (
        f"<p class='muted' data-source>Business date {html.escape(', '.join(dates))} · "
        f"{html.escape(read_from)} · log scale</p>"
    )
    svg = (
        f"<svg role='img' aria-label='Reference rates of the euro' viewBox='0 0 {width} {height}' "
        f"width='100%' preserveAspectRatio='xMinYMin meet'>{''.join(bars)}</svg>"
    )
    return _html(_page(theme, caption + svg))


async def dataset_ages(lake: Lake, query: dict[str, str], instance: str = "") -> tuple[int, str, bytes]:
    theme = query.get("theme", "dark")
    try:
        ages = await lake.sources.ages(now_ns(), instance)
    except Refused as why:
        return _declined(query, why)
    rows = [asdict(age) for age in ages]
    if query.get("raw") == "true":
        return _json(rows)
    if not rows:
        return _html(_empty(theme, "This workspace is not entitled to any dataset yet."))
    shown = [
        {
            **row,
            "entitled": "Entitled" if row["entitled"] else "Not entitled",
            "alive_at": row["alive_at"] or "No liveness recorded",
        }
        for row in rows
    ]
    columns = [
        ("dataset", "Dataset"),
        ("vendor", "Vendor"),
        ("entitled", "Entitlement"),
        ("alive_at", "Last heard"),
        ("age_seconds", "Age (s)"),
        ("stale_after_seconds", "Stale after (s)"),
        ("valid_rows", "Valid rows"),
    ]
    return _html(_page(theme, _table(columns, shown)))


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


Endpoint = Callable[[Lake, dict[str, str], str], Awaitable[tuple[int, str, bytes]]]

ENDPOINTS: dict[str, Endpoint] = {
    "fx_rates_table": fx_rates_table,
    "fx_rates_chart": fx_rates_chart,
    "dataset_ages": dataset_ages,
    "instrument_lookup": instrument_lookup,
}


def source() -> dict[str, Any]:
    """The connection as `/app/data-connectors/api-source` lists it."""
    return {
        "id": SOURCE_ID,
        "uuid": SOURCE_ID,
        "name": SOURCE_NAME,
        "url": SOURCE_URL,
        "endpointHeaders": [],
        "isEntityBackend": True,
        "hasApiKey": False,
        "mcpServers": [],
    }


def _role_of(name: str, which: str) -> str:
    """The role a widget is served by: a source's widget (a dataset's rates,
    a source's dataset ages) by signal, the deployment's own by reporting."""
    if name == "dataset_ages" or (name.startswith("fx_rates_") and which):
        return BY_SOURCE
    return MASTERED


async def request(lake: Lake, caller: meridian.Caller, url: str) -> tuple[int, str, bytes]:
    """A widget request to the connection, by the URL the front end built."""
    parts = urlsplit(url)
    if f"{parts.scheme}://{parts.netloc}" != SOURCE_URL:
        return 403, "application/json", b'{"detail":"This workspace reads only the lake."}'
    path = parts.path.strip("/")
    query = {key: values[-1] for key, values in parse_qs(parts.query).items()}
    if path == "widgets.json":
        return 200, "application/json", json.dumps(await offered(lake, caller)).encode()
    if path == "apps.json":
        return 200, "application/json", json.dumps(starter(await offered(lake, caller))).encode()
    name, _, which = path.partition("/")
    endpoint = ENDPOINTS.get(name)
    if endpoint is None or "/" in which:
        return 404, "application/json", b'{"detail":"No such widget."}'
    role = _role_of(name, which)
    if not serves(caller, role):
        said = {"detail": f"This widget is served to whoever holds read or write on this plugin's {role} role."}
        return 403, "application/json", json.dumps(said).encode()
    return await endpoint(lake, query, unquote(which))
