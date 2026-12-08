"""The plugin's reads: its two role classes, and what each widget asks.

Every read goes through the plugin's sidecar, at the plugin's entitlements,
and records nothing. A read the lake declines is said as a refusal, with its
reason, never shown as an empty table.

The plugin holds two roles, and each read is made through the class of the
role it serves (SDK 0.38.0):

- `reporting` (`Lake`), the mastered reads. The instrument lookup:
  `resolve_identifier` by an identifier and `resolve_instrument` for the
  record (the role has no text search over the master; the lookup takes an
  identifier: a code, a pair, a FIGI, an ISIN, a ticker, a symbol at a
  source the plugin reads, or an instrument's ID). The latest reference rates: `resolve_identifier` for the euro's cash
  instrument by its ISO 4217 code, then `list_prices` for its closes from
  the deployment's default sources, by its source priority, the latest in
  force, each quoted in another currency's cash instrument. The read names
  no source: it is the deployment's own view, and each rate says the dataset
  the lake read it from.
- `signal` (`Sources`), the reads by source. The sources: `list_datasets`,
  each dataset this plugin may read, grouped by the data plugin that records
  it. One source's latest reference rates: `list_prices` from that dataset
  alone, by name, each answer naming it, never blended with another. Its
  datasets' ages: `list_datasets`, each dataset's liveness and entitlement.
  The role has no master reads, so the euro's cash instrument and each
  currency's code are the reporting class's.

Each read is given `READ_SECONDS` in all. A read the lake does not answer in
that time, or fails, is said in a line (`Unanswered`), never as a stack
trace or a wait without end.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import TypeVar

import meridian
from meridian.plugin.v1 import operations_pb2 as ops
from meridian.roles import reporting
from meridian.roles import signal as signal_role

log = logging.getLogger("workspace")

NS = 1_000_000_000

#: The currency whose cash instrument the reference rates price.
BASE = "EUR"

#: The data type a dataset declares when it records prices.
PRICE = "meridian.v1.Price"

#: How long a read may take in all, in seconds, before the page says the
#: lake did not answer.
READ_SECONDS = 15.0

#: What a read failed with, by the SDK's kind of failure.
FAILED = {
    "timeout": "did not answer in time",
    "refused": "refused the read",
    "no handler": "has nothing answering the read",
    "handler error": "failed to answer",
    "invalid": "could not take the read",
    "not vouched for": "did not take this plugin's read",
}

T = TypeVar("T")

REASONS = {
    ops.UNANSWERED_REASON_NOT_ENTITLED: "not entitled",
    ops.UNANSWERED_REASON_NOT_COVERED: "not covered by any dataset",
    ops.UNANSWERED_REASON_ASKED_SOURCE: "asked of its source, not answered yet",
    ops.UNANSWERED_REASON_SOURCE_SILENT: "its source states nothing for it",
    ops.UNANSWERED_REASON_UNRESOLVED: "its instrument is not resolved",
    ops.UNANSWERED_REASON_BEYOND_HISTORY: "beyond the dataset's history",
    ops.UNANSWERED_REASON_NOT_KEPT: "not kept",
    ops.UNANSWERED_REASON_QUARANTINED: "quarantined",
}


class Refused(Exception):
    """A read the deployment declined, said as it was declined."""

    #: How a page begins the line that says it.
    said = "Refused"


class HoldsNoRate(Refused):
    """A dataset that answered, and holds no rate of the euro: it quotes no
    pair, so it is no source of the euro's rates. No failure."""


#: The reasons a dataset answers that mean it holds no rate of the euro.
HOLDS_NONE = {ops.UNANSWERED_REASON_NOT_COVERED, ops.UNANSWERED_REASON_SOURCE_SILENT}


class Unanswered(Refused):
    """A read the lake did not answer: past its time, or failed."""

    said = "Not answered"


def moment(ns: int) -> str:
    """A time in nanoseconds as ISO 8601, in UTC; empty for none."""
    if not ns:
        return ""
    return datetime.fromtimestamp(ns / NS, UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class Rate:
    """One reference rate: the euro in `currency`, as the source quotes it."""

    pair: str
    currency: str
    rate: Decimal
    business_date: str
    valid_from: str
    recorded_at: str
    #: The dataset the lake read it from: the one named, or the one the
    #: deployment's source priority chose.
    dataset: str = ""


@dataclass(frozen=True)
class Listed:
    """One dataset the lake lists for this plugin."""

    dataset: str
    #: The data plugin instance that records it.
    instance: str
    vendor: str
    entitled: bool
    #: Whether it records prices: it declares them, or declares no type.
    prices: bool
    #: Who gathers it from its publishers, where it declares one (FRED).
    aggregator: str = ""
    #: The data types it declares.
    types: tuple[str, ...] = ()

    @property
    def named(self) -> str:
        """What its source is called: the aggregator it declares, where it
        declares one, else its vendor."""
        return self.aggregator or self.vendor


@dataclass(frozen=True)
class Source:
    """One data plugin, and the datasets of its that the lake lists."""

    instance: str
    name: str
    datasets: tuple[Listed, ...]

    @property
    def priced(self) -> list[Listed]:
        return [each for each in self.datasets if each.prices]


@dataclass(frozen=True)
class Age:
    """One dataset this plugin may read, and how old what it holds is."""

    dataset: str
    instance: str
    vendor: str
    entitled: bool
    alive_at: str
    age_seconds: int | None
    stale_after_seconds: int | None
    #: The rows of it the lake holds as valid, as its dataset listing counts
    #: them. The listing states no newest row's time.
    valid_rows: int


@dataclass(frozen=True)
class Found:
    """One instrument the master holds for a lookup."""

    asked: str
    instrument_id: str
    description: str
    asset_class: str
    currency: str
    identifiers: list[str] = field(default_factory=list)


def _asset_class(value: int) -> str:
    name = ops.AssetClass.Name(value) if value else "ASSET_CLASS_UNSPECIFIED"
    return name.removeprefix("ASSET_CLASS_").replace("_", " ").lower()


async def _within(budget: float, what: str, read: Awaitable[T]) -> T:
    """A read, held to its time; a failure said in a line."""
    try:
        return await asyncio.wait_for(read, budget)
    except TimeoutError:
        raise Unanswered(
            f"The lake did not answer {what} within {budget:g} s. Try again shortly."
        ) from None
    except meridian.CallFailed as failed:
        log.info("%s not answered: %s", what, failed)
        said = FAILED.get(failed.kind, "did not answer")
        raise Unanswered(f"The lake {said} for {what}. Try again shortly.") from None
    except meridian.NotGranted as failed:
        log.info("%s not granted: %s", what, failed)
        raise Refused(f"This plugin may not read {what}: {failed.reason}") from None


def _listed_of(read: ops.ListDatasetsResult) -> list[Listed]:
    allowed = {each.dataset: each.allowed for each in read.entitlements}
    out = []
    for ref in read.datasets:
        types = list(ref.declaration.data_types)
        out.append(
            Listed(
                dataset=ref.dataset,
                instance=ref.instance_id or ref.dataset.split(":", 1)[0],
                vendor=ref.vendor or ref.declaration.vendor,
                entitled=allowed.get(ref.dataset, False),
                prices=not types or PRICE in types,
                aggregator=ref.aggregator or ref.declaration.aggregator,
                types=tuple(types),
            )
        )
    return sorted(out, key=lambda each: each.dataset)


async def _closes(
    reader: reporting.Role | signal_role.Role,
    master: Lake,
    euro: str,
    dataset: str = "",
) -> tuple[list[Rate], list[ops.Unanswered]]:
    """The euro's latest closes, from one dataset by name or, with none
    named, at the deployment's source priority; and what was unanswered."""
    out: list[Rate] = []
    unanswered: list[ops.Unanswered] = []
    cursor = ""
    named = {"sources": ops.SourceChoice(named_datasets=[dataset])} if dataset else {}
    while True:
        page = await reader.list_prices(
            subjects=[meridian.SubjectRef(entity_id=euro)], kinds=["close"], cursor=cursor, **named
        )
        unanswered.extend(page.unanswered)
        for price in page.prices:
            if dataset and price.meta.source.dataset and price.meta.source.dataset != dataset:
                continue
            money = price.price
            code = money.currency_code or await master.code_of(money.instrument_id)
            out.append(
                Rate(
                    pair=f"{BASE}/{code}",
                    currency=code,
                    rate=meridian.as_decimal(money.amount),
                    business_date=price.meta.business_date,
                    valid_from=moment(price.meta.valid_from_ns),
                    recorded_at=moment(price.meta.recorded_at_ns),
                    dataset=price.meta.source.dataset or dataset,
                )
            )
        cursor = page.next_cursor
        if not cursor:
            break
    return sorted(out, key=lambda rate: rate.currency), unanswered


@dataclass(eq=False)
class Lake(reporting.Role):
    """The plugin's reporting role class: the mastered reads, nothing heard.
    Its `sources` is the signal role class, reading by source."""

    #: The ISO 4217 code of each cash instrument read, by its ID: master
    #: records, not anybody's data, held while the process runs.
    codes: dict[str, str] = field(default_factory=dict)
    #: How long each read may take in all, in seconds.
    budget: float = READ_SECONDS
    sources: Sources = field(init=False)

    def __post_init__(self) -> None:
        self.sources = Sources(self)

    async def _within(self, what: str, read: Awaitable[T]) -> T:
        return await _within(self.budget, what, read)

    async def instrument_of(self, scheme: str, value: str, source: str = "") -> str:
        """The instrument the master holds for one identifier, or ""."""
        found = await self.resolve_identifier(
            identifiers=[meridian.Identifier(scheme=scheme, value=value, source=source)]
        )
        return str(found.instrument_id) if found.found else ""

    async def by_symbol(self, word: str) -> str:
        """The instrument a source the plugin reads holds by its own symbol,
        `symbol:<word>@<instance>`: each instance of the datasets the plugin
        is entitled to, read side by side, the first found in name order."""
        read = await self.list_datasets()
        instances = sorted({each.dataset.partition(":")[0] for each in read.entitlements if each.allowed})
        found = await asyncio.gather(*(self.instrument_of("symbol", word, instance) for instance in instances))
        return next((each for each in found if each), "")

    async def by_word(self, word: str) -> str:
        """The instrument a word names: a ticker, or a symbol at a source the
        plugin reads."""
        return await self.instrument_of("ticker", word) or await self.by_symbol(word)

    async def code_of(self, instrument_id: str) -> str:
        """A cash instrument's ISO 4217 code, read from the master once."""
        if instrument_id not in self.codes:
            record = await self.resolve_instrument(instrument_id=instrument_id)
            codes = [
                each.value
                for each in record.instrument.identifiers
                if record.found and each.scheme == "iso4217"
            ]
            self.codes[instrument_id] = codes[0] if codes else instrument_id
        return self.codes[instrument_id]

    async def _missing(self, unanswered: list[ops.Unanswered]) -> str:
        """Why there is no reference rate to show, naming the dataset that
        holds them where the lake says which; empty where nothing is missing."""
        named = sorted(
            {
                each.dataset
                for each in unanswered
                if each.dataset and each.reason == ops.UNANSWERED_REASON_NOT_ENTITLED
            }
        )
        if named:
            return (
                "This plugin is not entitled to "
                + ", ".join(named)
                + ", which holds the reference rates: a deployment admin entitles it on Data sources."
            )
        listed = _listed_of(await self.list_datasets())
        if not listed:
            # The sidecar lists only what the plugin is entitled to, so an
            # entitlement withdrawn and a dataset never licensed read the same.
            return (
                "This plugin is not entitled to any dataset: a deployment admin "
                "licenses one and entitles this plugin to it on Data sources."
            )
        if not any(each.prices and each.entitled for each in listed):
            return (
                "No dataset this plugin reads records reference rates: a deployment admin "
                "licenses one and entitles this plugin to it on Data sources."
            )
        return ""

    async def _rates(self) -> list[Rate]:
        euro = await self.instrument_of("iso4217", BASE)
        if not euro:
            raise Refused(f"The deployment's master holds no cash instrument for {BASE}.")
        rates, unanswered = await _closes(self, self, euro)
        if not rates:
            missing = await self._missing(unanswered)
            if missing:
                raise Refused(missing)
        return rates

    async def rates(self) -> list[Rate]:
        """The latest reference rate of the euro in each currency, from the
        deployment's default sources by its source priority."""
        return await self._within("the reference rates", self._rates())

    async def priority_set(self) -> bool | None:
        """Whether the deployment has set a source priority for closing
        prices, which the reference rates are read at; none where the lake
        did not say."""
        try:
            read = await self._within("the source priority", self.list_source_priorities())
        except Refused:
            return None
        return any(
            each.data_type == PRICE and each.kind == ops.PRICE_KIND_CLOSE and each.datasets
            for each in read.priorities
        )

    async def lookup(self, query: str) -> list[Found]:
        """The master's records for an identifier: an ISO 4217 code or a
        pair of them (EUR/USD), a FIGI, an ISIN, an instrument's ID, a
        ticker, or a symbol at a source the plugin reads."""
        return await self._within("the lookup", self._lookup(query))

    async def _lookup(self, query: str) -> list[Found]:
        asked = query.strip()
        if not asked:
            return []
        pair = re.fullmatch(r"([A-Za-z]{3})\s*[/ ]?\s*([A-Za-z]{3})", asked)
        if pair and len(asked.replace("/", "").replace(" ", "")) == 6:
            tries = [("iso4217", pair.group(1).upper()), ("iso4217", pair.group(2).upper())]
        elif re.fullmatch(r"[A-Za-z]{3}", asked):
            tries = [("code", asked.upper())]
        elif re.fullmatch(r"(INS|LCL)-[0-9A-Za-z-]+", asked):
            # An ID is read as typed: the master's read by ID is exact, and
            # an ID may be a lower-case UUID.
            tries = [("id", asked)]
        elif re.fullmatch(r"BBG[0-9A-Z]{9}", asked.upper()):
            tries = [("figi", asked.upper())]
        elif re.fullmatch(r"[A-Z]{2}[0-9A-Z]{9}[0-9]", asked.upper()):
            tries = [("isin", asked.upper())]
        else:
            tries = [("word", asked.upper())]
        # Each try reads the master one read after the other (the
        # identifier, then its record); a pair's two tries are read side by
        # side, so a pair waits on two rounds of reads, as one code does.
        held = await asyncio.gather(*(self._one(kind, value) for kind, value in tries))
        found = [each for each in held if each is not None]
        return found

    async def _held(self, kind: str, value: str) -> str:
        """The instrument one try names, or "": each scheme it may be held
        under, in turn."""
        if kind == "id":
            return value
        if kind == "code":
            # A code first; a three-letter word the master holds no currency
            # for may be a ticker.
            return await self.instrument_of("iso4217", value) or await self.by_word(value)
        if kind == "figi":
            return await self.instrument_of("figi", value) or await self.instrument_of("share_class_figi", value)
        if kind == "word":
            return await self.by_word(value)
        return await self.instrument_of(kind, value)

    async def _one(self, kind: str, value: str) -> Found | None:
        """The master's record for one try, or None."""
        instrument = await self._held(kind, value)
        if not instrument:
            return None
        record = await self.resolve_instrument(instrument_id=instrument)
        if not record.found:
            return None
        held = record.instrument
        return Found(
            asked=value,
            instrument_id=held.instrument_id,
            description=held.description,
            asset_class=_asset_class(held.asset_class),
            currency=held.currency,
            identifiers=[f"{each.scheme}:{each.value}" for each in held.identifiers],
        )


@dataclass(eq=False)
class Sources(signal_role.Role):
    """The plugin's signal role class: the reads by source, each naming the
    dataset it read; nothing heard, nothing recorded."""

    #: The reporting class, whose master reads name the euro and each currency.
    master: Lake

    async def _within(self, what: str, read: Awaitable[T]) -> T:
        return await _within(self.master.budget, what, read)

    async def listed(self) -> list[Listed]:
        return _listed_of(await self.list_datasets())

    async def sources(self) -> list[Source]:
        """Each data plugin with a dataset the lake lists for this plugin,
        named by its datasets' aggregator where one is declared, else by
        their vendor: one with none listed is not among them."""
        listed = await self._within("the list of datasets", self.listed())
        by: dict[str, list[Listed]] = {}
        for each in listed:
            by.setdefault(each.instance, []).append(each)
        named = {key: next((d.named for d in held if d.named), key) for key, held in by.items()}
        twice = {name for name in named.values() if list(named.values()).count(name) > 1}
        out = [
            Source(
                instance=key,
                name=f"{named[key]} ({key})" if named[key] in twice else named[key],
                datasets=tuple(held),
            )
            for key, held in by.items()
        ]
        return sorted(out, key=lambda each: each.name.lower())

    async def _rates_of(self, dataset: str) -> list[Rate]:
        listed = {each.dataset: each for each in await self.listed()}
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
        euro = await self.master.instrument_of("iso4217", BASE)
        if not euro:
            raise Refused(f"The deployment's master holds no cash instrument for {BASE}.")
        rates, unanswered = await _closes(self, self.master, euro, dataset)
        if not rates and unanswered and all(each.reason in HOLDS_NONE for each in unanswered):
            silent = any(each.reason == ops.UNANSWERED_REASON_SOURCE_SILENT for each in unanswered)
            why = ": " + REASONS[ops.UNANSWERED_REASON_SOURCE_SILENT] if silent else ""
            raise HoldsNoRate(f"{dataset} holds no rate of the euro{why}.")
        if not rates and unanswered:
            reasons = sorted({REASONS.get(each.reason, "not answered") for each in unanswered})
            raise Refused(f"{dataset} did not answer: " + "; ".join(reasons) + ".")
        return rates

    async def rates_of(self, dataset: str) -> list[Rate]:
        """The latest reference rate of the euro in each currency one
        dataset holds one for, read from it by name."""
        return await self._within(f"the reference rates of {dataset}", self._rates_of(dataset))

    async def _ages(self, now_ns: int, instance: str) -> list[Age]:
        read = await self.list_datasets()
        allowed = {each.dataset: each.allowed for each in read.entitlements}
        out = []
        for ref in read.datasets:
            source = ref.instance_id or ref.dataset.split(":", 1)[0]
            if instance and source != instance:
                continue
            alive = max((each.alive_at_ns for each in ref.liveness), default=0)
            out.append(
                Age(
                    dataset=ref.dataset,
                    instance=source,
                    vendor=ref.vendor or ref.declaration.vendor,
                    entitled=allowed.get(ref.dataset, False),
                    alive_at=moment(alive),
                    age_seconds=(now_ns - alive) // NS if alive else None,
                    stale_after_seconds=ref.stale_after_ns // NS if ref.stale_after_ns else None,
                    valid_rows=ref.valid_count,
                )
            )
        return sorted(out, key=lambda age: age.dataset)

    async def ages(self, now_ns: int, instance: str = "") -> list[Age]:
        """Each dataset this plugin may read, of one data plugin where one
        is named: whether it is entitled, when its source was last heard
        alive, and how long ago."""
        return await self._within("the list of datasets", self._ages(now_ns, instance))


def now_ns() -> int:
    return int(datetime.now(UTC).timestamp() * NS)
