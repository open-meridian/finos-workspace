"""A stand-in for the plugin's sidecar, answering the lake's and the master's
reads here: the euro's cash instrument priced in three currencies on one
business date, by one dataset the plugin is entitled to unless told not.
The SDK's recorder, which the plugin's role class is bound to."""

from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import Any, cast

import meridian
from meridian.plugin.v1 import operations_pb2 as ops
from meridian.suites import Recorder

DATASET = "ecb:ecb_fx"
PRICE = "meridian.v1.Price"

#: Each dataset a stand-in may list: its data plugin instance, its vendor,
#: the data types it declares, and the euro's rates it holds.
DATASETS = {
    DATASET: ("ecb", "European Central Bank", [PRICE], {"USD": "1.1225", "GBP": "0.8712", "JPY": "171.43"}),
    "oanda:daily": ("oanda", "OANDA", [PRICE], {"USD": "1.1231"}),
    # FRED names each series' publisher as its vendor, and itself as the
    # aggregator.
    "fred:fred_public": ("fred", "Each series' publisher, as FRED states it", ["meridian.v1.Rate"], {}),
    # An equities dataset: it records prices, but holds no rate of the euro.
    "alpaca:daily": ("alpaca", "Alpaca", [PRICE], {}),
    # A dataset whose source states nothing for the euro.
    "quiet:daily": ("quiet", "Quiet Co", [PRICE], {}),
    # A dataset of rates that never answers in time.
    "late:daily": ("late", "Late Rates", [PRICE], {"USD": "1.1230"}),
    # A venue declaring prices, bars, quotes and trades: they hold the euro's
    # in dollars.
    "coinbase:live": (
        "coinbase", "Coinbase",
        [PRICE, "meridian.v1.Bar", "meridian.v1.Quote", "meridian.v1.Trade"],
        {"USD": "1.1228"},
    ),
    # A fund's prices, held by the source's own symbol for it.
    "tiingo:daily": ("tiingo", "Tiingo", [PRICE], {}),
    # A source of rates by series, held by the publisher's own symbols.
    "ny-fed:nyfed_rates": ("ny-fed", "Federal Reserve Bank of New York", ["meridian.v1.Rate"], {}),
    # The other two Federal Reserve sources of rates, as dev names them.
    "fed-board:fed_h15": ("fed-board", "Board of Governors of the Federal Reserve System", ["meridian.v1.Rate"], {}),
    "fred:fred_cited": ("fred", "Each series' publisher, as FRED states it", ["meridian.v1.Rate"], {}),
    # A source of option series.
    "tradier:options": ("tradier", "Tradier", ["meridian.v1.ListedSeries", "meridian.v1.Statistic"], {}),
    # A publisher's bill rates: one series, two kinds at each of three tenors.
    "us-treasury:ust_bills": ("us-treasury", "U.S. Department of the Treasury", ["meridian.v1.Rate"], {}),
    # A source of rates alone: a curve of three tenors.
    "nyfed:rates": ("nyfed", "New York Fed", ["meridian.v1.Rate"], {}),
    # A source declaring every type a widget reads: it is shown four.
    "kitchen:all": (
        "kitchen", "Kitchen Sink",
        [PRICE, "meridian.v1.Bar", "meridian.v1.Quote", "meridian.v1.Trade", "meridian.v1.Rate",
         "meridian.v1.Outcome", "meridian.v1.ListedSeries"],
        {},
    ),
}
#: The tenors, in months, of the curve nyfed:rates holds, with its rates.
CURVE = {1: "4.31", 12: "4.05", 120: "4.42"}
#: The aggregator a dataset declares, where it declares one.
AGGREGATORS = {"fred:fred_public": "FRED", "fred:fred_cited": "FRED"}
#: What a dataset answers ListPrices with instead of prices: the lake's
#: reason, or "slow" for no answer at all.
NOT_PRICED = {
    "alpaca:daily": ops.UNANSWERED_REASON_NOT_COVERED,
    "quiet:daily": ops.UNANSWERED_REASON_SOURCE_SILENT,
    "late:daily": "slow",
}
DAY_NS = 1_763_596_800_000_000_000  # 2025-11-20T00:00:00Z
CASH = {"EUR": "INS-EUR", "USD": "INS-USD", "GBP": "INS-GBP", "JPY": "INS-JPY"}

#: One equity the master holds, by each of the schemes the lookup reads.
EQUITY = "INS-ACME"
EQUITY_IDS = {"figi": "BBG000ACME01", "isin": "US0000ACME07", "ticker": "ACME"}

#: A fund the master holds by its FIGI and by its source's own symbol, not
#: by a ticker, as the dev master holds VIGIX; and its price there.
FUND = "INS-VIGIX"
FUND_IDS = {("figi", "BBG000BRB7Y2", ""), ("symbol", "VIGIX", "tiingo")}
#: The listed security the master holds by its FIGI, as the dev master holds TQQQ.
LISTED = ("INS-TQQQ", ("figi", "BBG000QBB0J3", ""))
#: The symbol the same record holds at a source, with no ticker.
LISTED_SYMBOL = ("symbol", "TQQQ", "alpaca")
#: A share the master holds under an ID in the form a platform mints (a
#: lower-case UUID), by a three-letter ticker and its share-class FIGI alone.
SHARE = "INS-3f2b9c1e-7a4d-4e8b-9c0f-5d6a1b2c3e4f"
#: The listed records the master answers by ID: their identifiers and descriptions.
RECORDS = {
    LISTED[0]: ([LISTED[1], LISTED_SYMBOL], "ProShares UltraPro QQQ"),
    SHARE: ([("share_class_figi", "BBG001S5S399", ""), ("ticker", "IBM", "")], "International Business Machines"),
}
#: The rate series the master holds by their publisher's symbols, and their
#: overnight rates in ny-fed:nyfed_rates.
SERIES = {("symbol", "EFFR", "nyfed"): ("INS-EFFR", "3.89"), ("symbol", "SOFR", "nyfed"): ("INS-SOFR", "3.93")}
#: The bill rates' series, as the master holds it: by its publisher's
#: symbol, described by the publisher's title; and its rates in
#: us-treasury:ust_bills, by kind and tenor in weeks.
BILLS = ("INS-UST-BILLS", ("symbol", "Daily Treasury Bill Rates", "ustreasury"), "Daily Treasury Bill Rates")
BILL_RATES = {
    (ops.RATE_KIND_DISCOUNT, 4): "4.18", (ops.RATE_KIND_DISCOUNT, 26): "4.02", (ops.RATE_KIND_DISCOUNT, 52): "3.85",
    (ops.RATE_KIND_COUPON_EQUIVALENT, 4): "4.26", (ops.RATE_KIND_COUPON_EQUIVALENT, 26): "4.15",
    (ops.RATE_KIND_COUPON_EQUIVALENT, 52): "4.01",
}
FUND_PRICES = {"tiingo:daily": "248.60"}

#: The master's reads, which a stand-in told to can make wait.
MASTER = {"ResolveIdentifier", "ResolveInstrument"}


def wire(text: str) -> ops.Decimal:
    amount = Decimal(text)
    scale = max(0, -int(amount.as_tuple().exponent))
    return ops.Decimal(low=int(amount.scaleb(scale)), scale=scale)


class _Named:
    def __getattr__(self, name: str) -> str:
        return name


#: The valid rows the lake holds of DATASET, as dev's lake counted them on
#: 2026-12-01.
VALID_ROWS = 175


class Sidecar(Recorder):
    identity = meridian.Identity("workspace", roles=("reporting", "signal"))
    grants = meridian.Grants()

    def __init__(
        self,
        entitled: bool = True,
        alive_ns: int = DAY_NS,
        listed: bool = True,
        master_delay: float = 0.0,
        others: tuple[str, ...] = (),
        lake: str = "",
        priority: tuple[str, ...] = (),
    ) -> None:
        super().__init__("workspace")
        self.entitled = entitled
        #: Whether ListDatasets names the dataset at all. A deployment's
        #: sidecar names only what the plugin is entitled to: with the one
        #: entitlement withdrawn, it names none.
        self.listed = listed
        self.alive_ns = alive_ns
        #: How long each master read takes here, in seconds: a deployment's
        #: master answers over the network, never at once.
        self.master_delay = master_delay
        #: The datasets listed besides the ECB's, each entitled.
        self.others = others
        #: How the lake fails, where it does: "slow" never answers in time,
        #: "slow once" its first read of prices alone, "refused" refuses
        #: every read.
        self.lake = lake
        #: The deployment's source priority for closing prices: the datasets
        #: a deployment admin set, first to last; none where none is set.
        self.priority = priority
        self.read: list[str] = []
        #: The datasets each ListPrices named, by name; empty for none.
        self.asked_sources: list[list[str]] = []
        #: Each identifier the master was asked for: scheme, value, source.
        self.identifiers: list[tuple[str, str, str]] = []

    def _operations(self) -> Any:
        return _Named()

    async def _operate(self, method: Any, params: Any) -> Any:
        self.read.append(cast(str, method))
        if self.master_delay and method in MASTER:
            await asyncio.sleep(self.master_delay)
        if self.lake == "slow once" and method == "ListPrices":
            self.lake = ""
            await asyncio.sleep(3600)
        if self.lake == "slow" and method in ("ListDatasets", "ListPrices"):
            await asyncio.sleep(3600)
        if self.lake == "refused" and method in ("ListDatasets", "ListPrices"):
            raise meridian.CallFailed(method, "refused", "the lake is not taking reads")
        if method == "ListDatasets":
            listed = ([DATASET] if self.listed else []) + list(self.others)
            return ops.ListDatasetsResult(
                datasets=[
                    ops.DatasetRef(
                        dataset=name,
                        instance_id=DATASETS[name][0],
                        vendor=DATASETS[name][1],
                        aggregator=AGGREGATORS.get(name, ""),
                        declaration=ops.DatasetDeclaration(
                            vendor=DATASETS[name][1],
                            aggregator=AGGREGATORS.get(name, ""),
                            data_types=DATASETS[name][2],
                        ),
                        liveness=[ops.DatasetLiveness(dataset=name, alive_at_ns=self.alive_ns)]
                        if self.alive_ns
                        else [],
                        valid_count=VALID_ROWS if name == DATASET else 0,
                    )
                    for name in listed
                ],
                entitlements=[
                    ops.DatasetEntitlement(dataset=name, allowed=self.entitled if name == DATASET else True)
                    for name in listed
                ],
            )
        if method == "ResolveIdentifier":
            code = params.identifiers[0].value
            asked = (params.identifiers[0].scheme, code, params.identifiers[0].source)
            self.identifiers.append(asked)
            if asked in FUND_IDS:
                return ops.ResolveIdentifierResult(found=True, instrument_id=FUND)
            for held, (ids, _) in RECORDS.items():
                if asked in ids:
                    # The master matches an identifier's source exactly.
                    return ops.ResolveIdentifierResult(found=True, instrument_id=held)
            if asked in SERIES:
                return ops.ResolveIdentifierResult(found=True, instrument_id=SERIES[asked][0])
            if asked == BILLS[1]:
                return ops.ResolveIdentifierResult(found=True, instrument_id=BILLS[0])
            if params.identifiers[0].scheme == "iso4217" and code in CASH:
                return ops.ResolveIdentifierResult(found=True, instrument_id=CASH[code])
            if EQUITY_IDS.get(params.identifiers[0].scheme) == code:
                return ops.ResolveIdentifierResult(found=True, instrument_id=EQUITY)
            return ops.ResolveIdentifierResult(found=False)
        if method == "ResolveInstrument":
            if params.instrument_id in RECORDS:
                # The master reads a record by its ID exactly, case and all.
                ids, description = RECORDS[params.instrument_id]
                return ops.ResolveInstrumentResult(
                    found=True,
                    instrument=ops.InstrumentRecord(
                        instrument_id=params.instrument_id,
                        identifiers=[ops.Identifier(scheme=k, value=v, source=src) for k, v, src in ids],
                        asset_class=ops.ASSET_CLASS_EQUITY,
                        currency="USD",
                        description=description,
                    ),
                )
            if params.instrument_id == BILLS[0]:
                return ops.ResolveInstrumentResult(
                    found=True,
                    instrument=ops.InstrumentRecord(
                        instrument_id=BILLS[0],
                        identifiers=[ops.Identifier(scheme=BILLS[1][0], value=BILLS[1][1], source=BILLS[1][2])],
                        description=BILLS[2],
                    ),
                )
            if params.instrument_id == EQUITY:
                return ops.ResolveInstrumentResult(
                    found=True,
                    instrument=ops.InstrumentRecord(
                        instrument_id=EQUITY,
                        identifiers=[ops.Identifier(scheme=k, value=v) for k, v in EQUITY_IDS.items()],
                        asset_class=ops.ASSET_CLASS_EQUITY,
                        currency="USD",
                        description="Acme common stock",
                    ),
                )
            codes = {v: k for k, v in CASH.items()}
            code = codes.get(params.instrument_id)
            if code is None:
                return ops.ResolveInstrumentResult(found=False)
            return ops.ResolveInstrumentResult(
                found=True,
                instrument=ops.InstrumentRecord(
                    instrument_id=params.instrument_id,
                    identifiers=[ops.Identifier(scheme="iso4217", value=code)],
                    asset_class=ops.ASSET_CLASS_CASH,
                    currency=code,
                    description=f"{code} cash",
                ),
            )
        if method == "ListPrices":
            named = list(params.sources.named_datasets) if params.HasField("sources") else []
            dataset = named[0] if named else DATASET
            self.asked_sources.append(named)
            if NOT_PRICED.get(dataset) == "slow":
                await asyncio.sleep(3600)
            if dataset in NOT_PRICED:
                return ops.ListPricesResult(
                    unanswered=[ops.Unanswered(dataset=dataset, reason=cast(Any, NOT_PRICED[dataset]))]
                )
            subject = params.subjects[0].entity_id if params.subjects else ""
            if dataset in FUND_PRICES:
                held = subject == FUND
                return ops.ListPricesResult(
                    prices=[
                        ops.Price(
                            meta=ops.ObservationMeta(
                                subjects=[ops.SubjectRef(entity_id=FUND)],
                                source=ops.Source(dataset=dataset),
                                valid_from_ns=DAY_NS,
                                business_date="2025-11-20",
                            ),
                            kind=ops.PRICE_KIND_CLOSE,
                            price=ops.Money(amount=wire(FUND_PRICES[dataset]), instrument_id=CASH["USD"]),
                        )
                    ]
                    if held
                    else [],
                    unanswered=[] if held else [ops.Unanswered(dataset=dataset, reason=ops.UNANSWERED_REASON_NOT_COVERED)],
                )
            if dataset == DATASET and not self.entitled:
                return ops.ListPricesResult(
                    unanswered=[
                        ops.Unanswered(dataset=DATASET, reason=ops.UNANSWERED_REASON_NOT_ENTITLED)
                    ]
                )
            return ops.ListPricesResult(
                prices=[
                    ops.Price(
                        meta=ops.ObservationMeta(
                            subjects=[ops.SubjectRef(entity_id=CASH["EUR"])],
                            source=ops.Source(dataset=dataset),
                            valid_from_ns=DAY_NS + 15 * 3600 * 1_000_000_000,
                            recorded_at_ns=DAY_NS + 16 * 3600 * 1_000_000_000,
                            business_date="2025-11-20",
                        ),
                        kind=ops.PRICE_KIND_CLOSE,
                        price=ops.Money(amount=wire(rate), instrument_id=CASH[code]),
                    )
                    for code, rate in DATASETS[dataset][3].items()
                ]
            )
        if method in ("ListBars", "ListQuotes", "ListTrades", "ListRates", "ListSeries"):
            dataset = list(params.sources.named_datasets)[0] if params.HasField("sources") else ""
            self.asked_sources.append([dataset])
            return self._venue(method, dataset, params)
        if method == "ListSourcePriorities":
            return ops.ListSourcePrioritiesResult(
                priorities=[
                    ops.SourcePriority(
                        data_type="meridian.v1.Price", kind=ops.PRICE_KIND_CLOSE, datasets=list(self.priority)
                    )
                ]
                if self.priority
                else []
            )
        if method == "ListOutcomes":
            return ops.ListOutcomesResult()
        if method == "ListExpirations":
            return ops.ListExpirationsResult()
        raise AssertionError(f"the workspace read {method}, which no stand-in here answers")

    def _venue(self, method: str, dataset: str, params: Any) -> Any:
        """A venue's or a rate source's rows: coinbase:live's bar, quote and
        trade of the euro in dollars, nyfed:rates' curve; none elsewhere."""
        subject = params.subjects[0].entity_id if params.subjects else ""

        def meta(hours: int) -> ops.ObservationMeta:
            return ops.ObservationMeta(
                subjects=[ops.SubjectRef(entity_id=subject)],
                source=ops.Source(dataset=dataset),
                valid_from_ns=DAY_NS + hours * 3600 * 1_000_000_000,
                business_date="2025-11-20",
            )

        def usd(text: str) -> ops.Money:
            return ops.Money(amount=wire(text), instrument_id=CASH["USD"])

        held = dataset == "coinbase:live" and subject == CASH["EUR"]
        if method == "ListBars":
            bars = [
                ops.Bar(meta=meta(h), open=usd("1.1200"), high=usd("1.1240"), low=usd("1.1190"),
                        close=usd(close), volume=wire("1500"))
                for h, close in ((1, "1.1210"), (2, "1.1228"))
            ] if held else []
            return ops.ListBarsResult(bars=bars)
        if method == "ListQuotes":
            quotes = [ops.Quote(meta=meta(2), bid=usd("1.1227"), ask=usd("1.1229"))] if held else []
            return ops.ListQuotesResult(quotes=quotes)
        if method == "ListTrades":
            trades = [ops.Trade(meta=meta(2), price=usd("1.1228"), quantity=wire("250"))] if held else []
            return ops.ListTradesResult(trades=trades)
        if method == "ListRates" and dataset == "ny-fed:nyfed_rates":
            held = {series: rate for series, rate in SERIES.values()}
            return ops.ListRatesResult(
                rates=[
                    ops.Rate(
                        meta=ops.ObservationMeta(
                            subjects=[each], source=ops.Source(dataset=dataset),
                            valid_from_ns=DAY_NS, business_date="2025-11-20",
                        ),
                        kind=ops.RATE_KIND_FIXING,
                        value=ops.UnitValue(value=wire(held[each.entity_id])),
                    )
                    for each in params.subjects
                    if each.entity_id in held
                ]
            )
        if method == "ListRates":
            rates = [
                ops.Rate(meta=meta(1), kind=ops.RATE_KIND_PAR_YIELD,
                         value=ops.UnitValue(value=wire(rate)),
                         tenor=ops.Tenor(count=months, unit=ops.TENOR_UNIT_MONTH))
                for months, rate in CURVE.items()
            ] if dataset == "nyfed:rates" else []
            if dataset == "us-treasury:ust_bills" and subject == BILLS[0]:
                rates = [
                    ops.Rate(meta=meta(1), kind=kind, value=ops.UnitValue(value=wire(rate)),
                             tenor=ops.Tenor(count=weeks, unit=ops.TENOR_UNIT_WEEK))
                    for (kind, weeks), rate in BILL_RATES.items()
                ]
            return ops.ListRatesResult(rates=rates)
        return ops.ListSeriesResult()
