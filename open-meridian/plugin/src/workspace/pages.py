"""The plugin's page: FINOS Workspace's front end, and what it asks of the
plugin's own origin.

Two tabs are declared, as every page is:

- **Workspace** (`/`), under Open and View: the front end. Its own routes
  (`/app/...`), its files and its `/app` API (under `/api`) are served under
  the same levels, by `dispatch` below, since the SDK's pages declare exact
  paths and the front end has hundreds of files.
- **Datasets** (`/datasets`), under Manage: the reporting role's common page,
  each dataset the plugin reads and whether it is entitled to it.

The plugin holds two roles, and each page, route and setting names the roles
it serves: the Workspace page both; the Datasets page both, each role's
first use being the datasets it reads.

Each read the Workspace page shows is also a read tool on the deployment's
MCP surface, under the same levels (Open and View) and the same role:
`read_fx_rates` (the Open Meridian folder's rates table and chart, at the
deployment's source priority) and `read_instrument` (the instrument lookup)
for `reporting`; `read_dataset_ages` (one source's dataset ages, or every
source's), `read_fx_comparison` (the Open Meridian folder's comparison of the
sources' rates) and one for each kind of source widget, reading the dataset
it is given (`read_source_latest_prices`, `read_source_price_history`,
`read_source_rates`, `read_source_rate_history`, `read_source_markets`,
`read_source_option_chain`) for `signal`. Each reads what its widget reads,
through the same role class, and is refused as its widget is.

Who is asking is the `Meridian-Caller` header the sidecar forwarded, every
time. Nothing here sets a cookie or keeps a session. A request that changes
something (any method but GET and HEAD) must carry `X-Workspace-Client: web`,
which Workspace's front end sends to its API and a page of another origin
cannot send without a preflight this plugin never answers.

Every answer carries the Content-Security-Policy: the page reaches only its
own origin (`connect-src 'self'`), and loads images and fonts only from it
or inline.
"""

from __future__ import annotations

import json
import logging
import mimetypes
from dataclasses import asdict, dataclass, field, fields
from decimal import Decimal
from pathlib import Path

import meridian
from meridian.roles import reporting
from meridian.v1 import sidecar_pb2

from . import api, source_widgets, widgets
from .lake import Age, Found, Lake, Rate, Refused, Unanswered, now_ns

log = logging.getLogger("workspace")

TITLE = "Workspace"

#: What Workspace's tab bar and title name: the deployment's page, not upstream.
WL_NAME = "Open Meridian workspace"

#: Where the front end's built files are: the image's `/plugin/web`.
WEB = Path("/plugin/web")

#: The stylesheet mapping Workspace's look onto the kit's tokens.
THEME = Path(__file__).parent / "theme.css"
THEME_PATH = "/open-meridian/theme.css"

#: The levels the front end is served under: Open and View.
SERVED = frozenset({sidecar_pb2.ACCESS_LEVEL_WRITE, sidecar_pb2.ACCESS_LEVEL_READ})

#: The front end's own pages this never serves: its sign-in, password reset,
#: 2FA, admin area and OAuth callback.
NEVER_SHOWN = ("/login", "/reset-password", "/2fa", "/admin", "/oauth")

CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self' 'unsafe-eval' 'wasm-unsafe-eval' blob:",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob:",
        "font-src 'self' data:",
        "connect-src 'self'",
        "frame-src 'self' blob: data:",
        "worker-src 'self' blob:",
        "media-src 'self' data: blob:",
        "manifest-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
    ]
)

#: Workspace's runtime configuration, as its `config.js` would set it: the API
#: on this origin, no sign-in of its own, no copilot, no companion mode, no
#: outside documentation, no scripts in HTML widgets.
CONFIG = {
    "urls": {"backend": api.PREFIX, "ai": ""},
    "authentication": {
        "allowEmailLogin": False,
        "identityProviders": [],
        "sendUserEmailAsHeader": False,
    },
    "authProviders": {"googleClientId": ""},
    "copilot": {
        "enabled": False,
        "defaultCopilot": False,
        "documentationLinks": False,
        "aiEnhancements": False,
        "saveSkillFromChat": False,
        "showCustomKey": False,
    },
    "ui": {
        "showCompanionMode": False,
        "showMinimizeWidget": True,
        "showExternalDocLinks": False,
        "showHelpDocumentation": False,
        "showChangelog": False,
        "showCopilotSwitcher": False,
        "showRemoveFromOrg": False,
        "defaultTheme": "dark",
    },
    "data": {"allowHtmlJsExecution": False},
    "links": {"docsUrl": ""},
    "contact": {"supportEmail": ""},
    "whiteLabel": {"name": WL_NAME, "stylesheet": THEME_PATH},
}

CONFIG_JS = ("window.__APP_CONFIG__ = " + json.dumps(CONFIG, indent=2) + ";\n").encode()

mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("font/woff2", ".woff2")


def _headers(cache: str) -> tuple[tuple[str, str], ...]:
    return (
        ("content-security-policy", CSP),
        ("x-content-type-options", "nosniff"),
        ("referrer-policy", "no-referrer"),
        ("cache-control", cache),
    )


def _bytes(
    body: bytes,
    content_type: str,
    status: int = 200,
    cache: str = "no-store",
    more: tuple[tuple[str, str], ...] = (),
) -> meridian.Response:
    return meridian.Response(body, status, content_type, (*_headers(cache), *more))


def _said(status: int, text: str) -> meridian.Response:
    return _bytes(text.encode(), "text/plain; charset=utf-8", status)


class Workspace(meridian.Pages):
    """The declared tabs, and Workspace's front end and `/app` API under them."""

    def __init__(self, lake: Lake | None = None, web: Path = WEB) -> None:
        super().__init__(TITLE, templates=Path(__file__).parent / "templates")
        self.lake = lake or Lake()
        self.web = web

    async def dispatch(self, request: meridian.Request) -> meridian.Response:
        method = request.method.upper()
        declared = (request.path, "GET" if method == "HEAD" else method)
        if declared in self._declared_paths():
            return await super().dispatch(request)
        if request.caller.level not in SERVED:
            return _said(403, "This page is served under Open and View.")
        answer = await self._serve(request, method)
        if method == "HEAD":
            return meridian.Response(b"", answer.status, answer.content_type, answer.headers)
        return answer

    def _declared_paths(self) -> set[tuple[str, str]]:
        tabs = {(page.path, "GET") for page in self.declared}
        return tabs | {(tool.path, tool.method) for tool in self.tools}

    async def _serve(self, request: meridian.Request, method: str) -> meridian.Response:
        path = request.path
        if path == api.PREFIX or path.startswith(api.PREFIX + "/"):
            if method not in ("GET", "HEAD") and request.headers.get("x-workspace-client") != "web":
                return _said(403, "A change is sent by this workspace's own page.")
            answered = await api.answer(
                self.lake, request.caller, method, path[len(api.PREFIX) :], request.body
            )
            return _bytes(answered.body, answered.content_type, answered.status, more=answered.headers)
        if method not in ("GET", "HEAD"):
            return _said(405, "Only the API takes a change.")
        if path == "/config.js":
            return _bytes(CONFIG_JS, "application/javascript")
        if path == THEME_PATH:
            return _bytes(THEME.read_bytes(), "text/css; charset=utf-8")
        if any(path == each or path.startswith(each + "/") for each in NEVER_SHOWN):
            return _said(404, "Not served: this workspace's sign-in is the deployment's.")
        found = self._file(path)
        if found is not None:
            kind = mimetypes.guess_type(found.name)[0] or "application/octet-stream"
            hashed = found.parent == self.web and found.name.count(".") >= 2
            cache = "public, max-age=31536000, immutable" if hashed else "no-cache"
            return _bytes(found.read_bytes(), kind, cache=cache)
        if "." in path.rsplit("/", 1)[-1]:
            return _said(404, "No such file.")
        return self.index()

    def _file(self, path: str) -> Path | None:
        if path in ("", "/", "/index.html"):
            return None
        target = (self.web / path.lstrip("/")).resolve()
        if self.web.resolve() not in target.parents or not target.is_file():
            return None
        return target

    def index(self) -> meridian.Response:
        """The front end's page, for any of its own routes."""
        return _bytes((self.web / "index.html").read_bytes(), "text/html; charset=utf-8")


pages = Workspace()


def use(lake: Lake) -> None:
    """The role class the pages read through: the one the plugin runs."""
    pages.lake = lake


@pages.page("/", TITLE, levels=["write", "read"], roles=["reporting", "signal"])
async def workspace(request: meridian.Request) -> meridian.Response:
    """FINOS Workspace's front end: dashboards of widgets reading the lake,
    whose home is `/app` (its own `/` sends a visitor to its sign-in)."""
    query = "&".join(f"{key}={value}" for key, value in request.query.items() if key.startswith("om-"))
    where = "/app" + (f"?{query}" if query else "")
    return meridian.Response(b"", 302, "text/plain", (*_headers("no-store"), ("location", where)))


@pages.page(
    "/datasets",
    "Datasets",
    levels="admin",
    roles=["reporting", "signal"],
    answers=reporting.DatasetsRead,
    name="read_datasets",
)
async def datasets(request: meridian.Request) -> meridian.Response:
    """Each dataset this plugin reads, whether it is entitled to it and to
    which fields."""
    read = await pages.lake.list_datasets()
    mine = {each.dataset: each for each in read.entitlements}
    said = reporting.DatasetsRead(
        datasets=[
            reporting.DatasetRead(
                dataset=ref.dataset,
                entitled=ref.dataset in mine and mine[ref.dataset].allowed,
                fields=list(mine[ref.dataset].fields) if ref.dataset in mine else [],
                misses=ref.miss_count,
            )
            for ref in read.datasets
        ]
    )
    return pages.answer("datasets.html", said)


#: The read tools' paths: under none of the front end's own.
TOOLS = "/tools"

#: The levels the front end is served under, which its reads' tools serve.
READ_LEVELS = ["write", "read"]


@dataclass(frozen=True)
class RatesRead:
    """The latest reference rates, as the rates table and chart show them."""

    rates: list[Rate] = field(default_factory=list)


@dataclass(frozen=True)
class AgesAsked:
    """Which source's datasets, as its dataset ages widget shows them."""

    source: str = field(
        default="",
        metadata={
            "description": "The data plugin instance whose datasets to list (ecb); empty for every one",
            "max_length": 128,
        },
    )


@dataclass(frozen=True)
class AgesRead:
    """Each dataset this plugin may read, as the dataset ages widget shows it."""

    datasets: list[Age] = field(default_factory=list)


@dataclass(frozen=True)
class ComparisonRead:
    """Each source's latest rate of each pair two or more sources quote,
    beside the pair's highest, lowest, median and spread, as the comparison
    widget shows them; and each dataset not read, with why."""

    pairs: list[widgets.Compared] = field(default_factory=list)
    not_read: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class LookupAsked:
    """What the instrument lookup is asked."""

    query: str = field(
        metadata={
            "description": "An ISO 4217 code or a pair of them (EUR/USD), a FIGI, an ISIN, "
            "a ticker, or an instrument's ID",
            "max_length": 64,
        }
    )


@dataclass(frozen=True)
class LookupRead:
    """The master's records for what was asked, as the lookup widget shows them."""

    found: list[Found] = field(default_factory=list)


def _rows(records: list) -> list[dict]:
    return [{key: ("" if value is None else value) for key, value in asdict(each).items()} for each in records]


def _refuse(why: Refused) -> None:
    pages.refuse(str(why), reason="unavailable" if isinstance(why, Unanswered) else "declined")


RATE_COLUMNS = [
    ("pair", "Pair"),
    ("rate", "Rate"),
    ("business_date", "Business date"),
    ("valid_from", "Time"),
]


@pages.route(
    f"{TOOLS}/fx-rates",
    levels=READ_LEVELS,
    roles=["reporting"],
    answers=RatesRead,
    name="read_fx_rates",
)
async def read_fx_rates(request: meridian.Request) -> meridian.Response:
    """The latest reference rate of the euro in each currency, with its
    business date, its time and the dataset the lake read it from, from the
    deployment's default sources: what the Open Meridian group's rates table
    and chart on the Workspace page show."""
    try:
        rates = await pages.lake.rates()
    except Refused as why:
        _refuse(why)
    return pages.answer(
        "read.html", RatesRead(rates=rates), heading="Latest FX reference rates",
        columns=RATE_COLUMNS, rows=_rows(rates), empty="The lake holds no reference rate yet.",
    )


@pages.route(
    f"{TOOLS}/dataset-ages",
    levels=READ_LEVELS,
    roles=["signal"],
    params=AgesAsked,
    answers=AgesRead,
    name="read_dataset_ages",
)
async def read_dataset_ages(request: meridian.Request) -> meridian.Response:
    """Each dataset this plugin may read, of one source or of each: whether
    it is entitled, when its source was last heard and how long ago, as each
    source's dataset ages widget on the Workspace page shows it."""
    source = request.params.source if request.params is not None else ""
    try:
        ages = await pages.lake.sources.ages(now_ns(), source)
    except Refused as why:
        _refuse(why)
    columns = [
        ("dataset", "Dataset"),
        ("instance", "Source"),
        ("vendor", "Vendor"),
        ("entitled", "Entitled"),
        ("alive_at", "Last heard"),
        ("age_seconds", "Age (s)"),
        ("valid_rows", "Valid rows"),
    ]
    return pages.answer(
        "read.html", AgesRead(datasets=ages), heading="Dataset ages",
        columns=columns, rows=_rows(ages), empty="This workspace is not entitled to any dataset yet.",
    )


@pages.route(
    f"{TOOLS}/fx-comparison",
    levels=READ_LEVELS,
    roles=["signal"],
    answers=ComparisonRead,
    name="read_fx_comparison",
)
async def read_fx_comparison(request: meridian.Request) -> meridian.Response:
    """Each source's latest reference rate of each pair two or more sources
    quote, each read by name, beside the pair's highest, lowest, median and
    spread between the highest and the lowest in basis points of the median,
    each row naming its dataset: what the Open Meridian folder's comparison
    widget on the Workspace page shows."""
    try:
        compared, not_read = await widgets.read_comparison(pages.lake)
    except Refused as why:
        _refuse(why)
    columns = [
        ("pair", "Pair"),
        ("source", "Source"),
        ("dataset", "Dataset"),
        ("rate", "Rate"),
        ("quoted", "As quoted"),
        ("business_date", "Business date"),
        ("time", "Time"),
        ("highest", "Highest"),
        ("lowest", "Lowest"),
        ("median", "Median"),
        ("spread_bp", "Spread (bp)"),
    ]
    return pages.answer(
        "read.html", ComparisonRead(pairs=compared, not_read=not_read),
        heading="FX reference rates compared across sources", columns=columns, rows=_rows(compared),
        empty="No pair is quoted by two or more sources yet.",
    )


@pages.route(
    f"{TOOLS}/instrument",
    levels=READ_LEVELS,
    roles=["reporting"],
    params=LookupAsked,
    answers=LookupRead,
    name="read_instrument",
)
async def read_instrument(request: meridian.Request) -> meridian.Response:
    """The deployment's master records for an identifier, as the Workspace
    page's instrument lookup shows them."""
    asked = request.params.query if request.params is not None else ""
    try:
        found = await pages.lake.lookup(asked)
    except Refused as why:
        _refuse(why)
    columns = [
        ("asked", "Asked"),
        ("instrument_id", "Instrument"),
        ("description", "Description"),
        ("asset_class", "Asset class"),
        ("currency", "Currency"),
    ]
    return pages.answer(
        "read.html", LookupRead(found=found), heading="Instrument lookup",
        columns=columns, rows=_rows(found), empty=f"The master holds no instrument for {asked!r}.",
    )


# Each source widget's read tool: the rows its widget shows, read from the
# dataset it names, or the one line it shows where the dataset holds none.


@dataclass(frozen=True)
class SourceAsked:
    """Which dataset a source's widget reads, and for which instruments."""

    dataset: str = field(
        metadata={
            "description": "The dataset to read, by name (tiingo:daily)",
            "max_length": 128,
        },
    )
    instruments: str = field(
        default="",
        metadata={
            "description": "The instruments, as the widget's parameter takes them: an ISO 4217 code "
            "or a pair, a FIGI, an ISIN, a ticker, an instrument's ID, or scheme:value@source, "
            "several separated by commas where the widget reads several; empty for those the "
            "widget starts on",
            "max_length": 1024,
        },
    )


@dataclass(frozen=True)
class LatestPrice:
    instrument: str
    kind: str
    price: Decimal | None
    currency: str
    confidence: Decimal | None
    business_date: str
    time: str
    dataset: str


@dataclass(frozen=True)
class PricePoint:
    time: str
    business_date: str
    value: Decimal | None
    currency: str
    dataset: str
    #: A bar's volume, where the history is read from bars.
    volume: Decimal | None = None
    #: The kind of price, where it is read from prices.
    kind: str = ""


@dataclass(frozen=True)
class Percentile:
    percentile: str
    value: Decimal


@dataclass(frozen=True)
class SeriesRate:
    series: str
    kind: str
    tenor: str
    value: Decimal | None
    business_date: str
    time: str
    dataset: str
    percentiles: list[Percentile] = field(default_factory=list)


@dataclass(frozen=True)
class Market:
    contract: str
    last_price: Decimal | None
    probability_pct: Decimal | None
    currency: str
    time: str
    outcome: str
    dataset: str


@dataclass(frozen=True)
class OptionSeries:
    underlying: str
    expiration: str
    put_or_call: str
    strike: str
    series: str
    expirations: str
    dataset: str


@dataclass(frozen=True)
class LatestPricesRead:
    """Each instrument's last price in the dataset, as its Latest prices widget shows it."""

    rows: list[LatestPrice] = field(default_factory=list)
    #: Where the dataset holds none: the one line the widget shows.
    note: str = ""


@dataclass(frozen=True)
class PriceHistoryRead:
    """One instrument's prices over 180 days, as its Price history widget shows them."""

    rows: list[PricePoint] = field(default_factory=list)
    note: str = ""


@dataclass(frozen=True)
class RatesSeriesRead:
    """Each series' rates, as its Rates or Rate history widget shows them."""

    rows: list[SeriesRate] = field(default_factory=list)
    note: str = ""


@dataclass(frozen=True)
class MarketsRead:
    """Each event contract's last price and outcome, as its Markets widget shows them."""

    rows: list[Market] = field(default_factory=list)
    note: str = ""


@dataclass(frozen=True)
class OptionChainRead:
    """One underlying's option series, as its Option chain widget shows them."""

    rows: list[OptionSeries] = field(default_factory=list)
    note: str = ""


def _record(cls: type, row: dict) -> object:
    """One of a widget's rows as its tool answers it."""
    names = {each.name for each in fields(cls)}
    values = {key: value for key, value in row.items() if key in names}
    if "percentiles" in values:
        held = sorted(values["percentiles"].items(), key=lambda each: float(each[0]))
        values["percentiles"] = [Percentile(str(p), v) for p, v in held]
    return cls(**values)


def _source_tool(kind: source_widgets.Kind, name: str, read: type, row: type, description: str) -> None:
    """The read tool of every source's widget of one kind."""

    async def view(request: meridian.Request) -> meridian.Response:
        asked = request.params if request.params is not None else SourceAsked(dataset="")
        dataset = asked.dataset
        note = ""
        rows: list[dict] = []
        try:
            listed = {each.dataset: each for each in await pages.lake.sources.listed()}
            held = listed.get(dataset)
            if held is not None and held.entitled and not source_widgets.declared(held) & kind.types:
                raise Refused(f"{dataset} declares no data a {kind.title} widget reads.")
            rows = await source_widgets.READS[kind.key](pages.lake, dataset, asked.instruments or None)
        except Refused as why:
            _refuse(why)
        except source_widgets.Empty as empty:
            note = str(empty)
        columns, shown = source_widgets.shown(kind.key, rows)
        return pages.answer(
            "read.html", read(rows=[_record(row, each) for each in rows], note=note),
            heading=f"{kind.title}: {dataset}", columns=columns, rows=shown, empty=note,
        )

    view.__name__ = name
    view.__doc__ = description
    pages.route(
        f"{TOOLS}/source-{kind.key.replace('_', '-')}",
        levels=READ_LEVELS,
        roles=["signal"],
        params=SourceAsked,
        answers=read,
        name=name,
        description=description,
    )(view)


_source_tool(
    source_widgets.LATEST, "read_source_latest_prices", LatestPricesRead, LatestPrice,
    "Each instrument's last price in one dataset, read from it by name, with its kind, "
    "currency, business date, time and confidence where stated: what that source's Latest "
    "prices widget on the Workspace page shows.",
)
_source_tool(
    source_widgets.HISTORY, "read_source_price_history", PriceHistoryRead, PricePoint,
    "One instrument's prices over 180 days in one dataset, read from it by name, from its "
    "bars where the dataset records them: what that source's Price history widget on the "
    "Workspace page shows.",
)
_source_tool(
    source_widgets.RATES, "read_source_rates", RatesSeriesRead, SeriesRate,
    "Each series' latest rate in one dataset, read from it by name, each tenor of a curve "
    "its own row: what that source's Rates widget on the Workspace page shows.",
)
_source_tool(
    source_widgets.RATE_HISTORY, "read_source_rate_history", RatesSeriesRead, SeriesRate,
    "One series' rates over a year in one dataset, read from it by name, with its "
    "percentiles where declared: what that source's Rate history widget on the Workspace "
    "page shows.",
)
_source_tool(
    source_widgets.MARKETS, "read_source_markets", MarketsRead, Market,
    "Event contracts in one dataset, read from it by name: each contract's last price as a "
    "probability, and its outcome once settled, as that source's Markets widget on the "
    "Workspace page shows them.",
)
_source_tool(
    source_widgets.CHAIN, "read_source_option_chain", OptionChainRead, OptionSeries,
    "One underlying's option expirations in one dataset, read from it by name, and the "
    "series of the nearest, each with its put or call and strike: what that source's "
    "Option chain widget on the Workspace page shows.",
)
