"""Each source's app holds three or four widgets, chosen by the data types
its datasets declare, each reading one dataset by name (batch 11, §1)."""

from __future__ import annotations

import html
import json
import sys
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from standin import Sidecar  # noqa: E402
from test_wrapper import catalogue, client, widget  # noqa: E402

from workspace import source_widgets, widgets  # noqa: E402
from workspace.lake import Listed, Source  # noqa: E402

RATE_WIDGETS = {"rates", "rate_history"}


def kinds_by_source(sidecar: Sidecar) -> dict[str, list[str]]:
    c, _ = client(sidecar)
    out: dict[str, list[str]] = {}
    for key, each in catalogue(c).items():
        if each["category"] != widgets.CATEGORY:
            out.setdefault(each["category"], []).append(key.partition("__")[0])
    return out


def test_a_source_declaring_only_rates_lists_only_rate_widgets() -> None:
    shown = kinds_by_source(Sidecar(others=("nyfed:rates", "fred:fred_public")))
    assert set(shown["New York Fed"]) == RATE_WIDGETS
    assert set(shown["FRED"]) == RATE_WIDGETS


def test_a_source_declaring_price_bar_quote_and_trade_lists_exactly_those_four(monkeypatch) -> None:
    # Where this plugin holds a standing want, quotes and recent trades are shown.
    monkeypatch.setattr(source_widgets, "HOLDS_STANDING_WANTS", True)
    shown = kinds_by_source(Sidecar(others=("coinbase:live",)))
    assert shown["Coinbase"] == ["latest_prices", "price_history", "quotes", "recent_trades"]


def test_no_source_s_app_holds_quotes_or_recent_trades_until_a_standing_want_is_held() -> None:
    # A one-off read of a live or stream dataset finds no rows: it keeps them
    # only while a standing want holds them.
    shown = kinds_by_source(Sidecar(others=("coinbase:live", "kitchen:all")))
    assert shown["Coinbase"] == ["latest_prices", "price_history"]
    assert not {"quotes", "recent_trades"} & {kind for kinds in shown.values() for kind in kinds}
    c, _ = client(Sidecar(others=("coinbase:live",)))
    refused = widget(c, "quotes/coinbase%3Alive", "&instruments=EUR")
    assert refused.status == 403 and "not in the Coinbase folder" in json.loads(refused.body)["detail"]


def test_no_source_lists_more_than_four() -> None:
    shown = kinds_by_source(Sidecar(others=tuple(source_widgets_all())))
    assert shown["Kitchen Sink"] and all(len(each) <= 4 for each in shown.values())
    # Where a source lists contracts, their markets come first.
    assert shown["Kitchen Sink"][0] == "markets"


def source_widgets_all() -> list[str]:
    from standin import DATASETS, DATASET

    return [name for name in DATASETS if name not in (DATASET, "late:daily")]


def test_an_empty_dataset_s_widget_answers_its_one_line_note_not_a_refusal() -> None:
    c, _ = client(Sidecar(others=("alpaca:daily",)))
    page = widget(c, "latest_prices/alpaca%3Adaily", "&instruments=EUR").text
    assert "data-empty" in page and "data-refused" not in page
    assert "alpaca:daily holds no prices for EUR yet" in page
    raw = widget(c, "latest_prices/alpaca%3Adaily", "&instruments=EUR&raw=true")
    assert raw.status == 200 and json.loads(raw.body) == []


def test_each_widget_reads_its_one_dataset_by_name_and_says_which(monkeypatch) -> None:
    monkeypatch.setattr(source_widgets, "HOLDS_STANDING_WANTS", True)
    c, sidecar = client(Sidecar(others=("coinbase:live",)))
    described = catalogue(c)["quotes__coinbase_live"]
    assert described["name"] == "Quotes: Coinbase" and "coinbase:live" in described["description"]
    sidecar.asked_sources.clear()
    page = widget(c, "quotes/coinbase%3Alive", "&instruments=EUR").text
    assert sidecar.asked_sources == [["coinbase:live"]]
    assert "From coinbase:live" in page and ">1.1227<" in page and ">1.1229<" in page
    row = json.loads(widget(c, "quotes/coinbase%3Alive", "&instruments=EUR&raw=true").body)[0]
    assert row["spread"] == 0.0002 and row["currency"] == "USD"


def test_the_rates_widget_draws_a_curve_where_one_series_holds_several_tenors() -> None:
    c, _ = client(Sidecar(others=("nyfed:rates",)))
    page = widget(c, "rates/nyfed%3Arates", "&instruments=EUR").text
    assert "<svg" in page and "Curve" in page and ">120M<" in page


def test_a_rates_widget_is_titled_by_its_source_and_names_its_series_as_the_master_describes_it() -> None:
    """The Treasury's Rates widget read "Rates: us-treasury:ust_bills" and
    each row's series "symbol:Daily Treasury Bill Rates@ustreasury", cut off
    in its panel. It is titled by the source the dataset declares, and names
    a series asked by an identifier as the master describes it: once, where
    every row is of that one series, with no column repeating it."""
    c, _ = client(Sidecar(others=("us-treasury:ust_bills",)))
    described = catalogue(c)["rates__us_treasury_ust_bills"]
    assert described["name"] == "Rates: U.S. Department of the Treasury"
    assert "us-treasury:ust_bills" in described["description"] and described["source"] == "us-treasury:ust_bills"
    bills = "/" + quote("us-treasury:ust_bills", safe="")
    rows = json.loads(widget(c, "rates" + bills, "&raw=true").body)
    assert {row["series"] for row in rows} == {"Daily Treasury Bill Rates"}
    assert [(row["kind"], row["tenor"]) for row in rows][:3] == [
        ("coupon equivalent", "4W"), ("coupon equivalent", "26W"), ("coupon equivalent", "52W")]
    page = html.unescape(widget(c, "rates" + bills).text)
    assert "symbol:" not in page and "@ustreasury" not in page
    assert "<th>Series</th>" not in page and "<td>Daily Treasury Bill Rates</td>" not in page
    assert "<svg" in page and "Daily Treasury Bill Rates; curve: coupon equivalent" in page
    # Several series: each row names its own, a series the master describes
    # not by the identifier's value.
    c, _ = client(Sidecar(others=("ny-fed:nyfed_rates",)))
    asked = quote("symbol:SOFR@nyfed, symbol:EFFR@nyfed")
    rows = json.loads(widget(c, "rates/ny-fed%3Anyfed_rates", f"&instruments={asked}&raw=true").body)
    assert sorted(row["series"] for row in rows) == ["EFFR", "SOFR"]
    assert "<th>Series</th>" in widget(c, "rates/ny-fed%3Anyfed_rates", f"&instruments={asked}").text


def test_the_price_history_reads_bars_where_the_dataset_records_them() -> None:
    c, sidecar = client(Sidecar(others=("coinbase:live",)))
    rows = json.loads(widget(c, "price_history/coinbase%3Alive", "&instruments=EUR&raw=true").body)
    assert [row["value"] for row in rows] == [1.121, 1.1228]
    assert "ListBars" in sidecar.read


def test_the_ecb_s_latest_prices_start_on_the_euro() -> None:
    c, _ = client()
    rows = json.loads(widget(c, "latest_prices/ecb%3Aecb_fx", "&raw=true").body)
    assert {row["currency"] for row in rows} == {"USD", "GBP", "JPY"}
    assert all(row["instrument"] == "EUR" and row["dataset"] == "ecb:ecb_fx" for row in rows)


def test_each_card_names_what_its_app_shows() -> None:
    source = Source(
        "coinbase",
        "Coinbase",
        (Listed("coinbase:live", "coinbase", "Coinbase", True, True, types=("meridian.v1.Price",)),),
    )
    assert source_widgets.about(source).startswith("Coinbase's latest prices and price history")
    assert "FX reference rates" not in source_widgets.about(source)


def test_dataset_ages_is_one_widget_in_the_open_meridian_app_with_a_source_filter() -> None:
    c, _ = client(Sidecar(others=("oanda:daily",)))
    shown = catalogue(c)
    assert not any(key.startswith("dataset_ages__") for key in shown)
    assert shown["dataset_ages"]["category"] == widgets.CATEGORY
    assert [p["paramName"] for p in shown["dataset_ages"]["params"]] == ["source"]
    every = json.loads(widget(c, "dataset_ages", "&raw=true").body)
    assert {row["dataset"] for row in every} == {"ecb:ecb_fx", "oanda:daily"}
    one = json.loads(widget(c, "dataset_ages", "&source=oanda&raw=true").body)
    assert [row["dataset"] for row in one] == ["oanda:daily"]


# The instruments each dataset's widgets start on.

#: The instruments each dataset's widgets start on, as the dev deployment's
#: master holds them: (dataset, widget kind, its default).
DEV_DEFAULTS = [
    ("tiingo:daily", "latest_prices", "symbol:VIGIX@tiingo"),
    ("tiingo:daily", "price_history", "symbol:VIGIX@tiingo"),
    ("ecb:ecb_fx", "latest_prices", "EUR"),
    ("ecb:ecb_fx", "price_history", "EUR/USD"),
    ("ecb:ecb_estr", "rates", "symbol:ESTR@ecb"),
    ("ecb:ecb_estr", "rate_history", "symbol:ESTR@ecb"),
    ("fed-board:daily", "latest_prices", "USD, EUR"),
    ("fed-board:daily", "price_history", "EUR/USD"),
    ("fed-board:fed_h15", "rates", "symbol:Daily Treasury Par Yield Curve Rates@ustreasury"),
    ("fed-board:fed_h15", "rate_history", "symbol:Daily Treasury Par Yield Curve Rates@ustreasury"),
    ("fred:fred_public", "rates",
     "symbol:FOMC target range upper bound@frb, symbol:FOMC target range lower bound@frb"),
    ("fred:fred_public", "rate_history", "symbol:FOMC target range upper bound@frb"),
    ("ny-fed:nyfed_rates", "rates", "symbol:SOFR@nyfed"),
    ("ny-fed:nyfed_rates", "rate_history", "symbol:SOFR@nyfed"),
    ("us-treasury:ust_bills", "rates", "symbol:Daily Treasury Bill Rates@ustreasury"),
    ("us-treasury:ust_bills", "rate_history", "symbol:Daily Treasury Bill Rates@ustreasury"),
    ("oanda:daily", "latest_prices", "EUR"),
    ("oanda:daily", "price_history", "EUR/USD"),
    ("truefx:daily", "latest_prices", "EUR"),
    ("truefx:daily", "price_history", "EUR/USD"),
    ("kraken:daily", "latest_prices", "EUR, USD"),
    ("kraken:daily", "price_history", "EUR/USD"),
    ("alpaca:daily", "latest_prices", "BBG000QBB0J3"),
    ("alpaca:daily", "price_history", "BBG000QBB0J3"),
    ("tradier:daily", "latest_prices", "BBG000QBB0J3"),
    ("tradier:daily", "price_history", "BBG000QBB0J3"),
    ("tradier:options", "option_chain", "BBG000QBB0J3"),
    ("pyth:rates", "rates", "symbol:Daily Treasury Par Yield Curve Rates@ustreasury"),
    ("pyth:rates", "rate_history", "symbol:Daily Treasury Par Yield Curve Rates@ustreasury"),
]

#: The types a dataset declares for a widget of each kind to be picked.
TYPES_OF = {
    "latest_prices": ("meridian.v1.Price",),
    "price_history": ("meridian.v1.Price",),
    "rates": ("meridian.v1.Rate",),
    "rate_history": ("meridian.v1.Rate",),
    "option_chain": ("meridian.v1.ListedSeries", "meridian.v1.Statistic"),
    "markets": ("meridian.v1.Outcome",),
}


def started_on(dataset: str, kind: str) -> str:
    """The instruments a source's widget of `kind` reading `dataset` starts on."""
    instance = dataset.partition(":")[0]
    held = Listed(dataset, instance, instance, True, True, types=TYPES_OF[kind])
    shown = source_widgets.descriptors(Source(instance, instance, (held,)))
    return shown[f"{kind}__{source_widgets._slug(dataset)}"]["params"][0]["value"]


@pytest.mark.parametrize(("dataset", "kind", "value"), DEV_DEFAULTS)
def test_each_dataset_s_widget_starts_on_its_default(dataset: str, kind: str, value: str) -> None:
    assert started_on(dataset, kind) == value


@pytest.mark.parametrize(
    ("dataset", "kind"),
    [("coinbase:daily", "latest_prices"), ("kalshi:outcomes", "markets"), ("pyth:commodities", "latest_prices"),
     ("fred:fred_cited", "rates"), ("ecb:ecb_fx", "rates")],
)
def test_a_dataset_with_no_default_starts_empty_and_keeps_its_note(dataset: str, kind: str) -> None:
    assert started_on(dataset, kind) == ""


def test_a_kind_s_widget_reads_the_first_dataset_with_a_default_for_it() -> None:
    # FRED's three rate datasets, all entitled, listed by name: the rate
    # widgets read the one its defaults name, not the first.
    held = tuple(
        Listed(f"fred:{name}", "fred", "fred", True, False, "FRED", ("meridian.v1.Rate",))
        for name in ("fred_cited", "fred_public", "fred_restricted")
    )
    picked = {kind.key: dataset.dataset for kind, dataset in source_widgets.pick(Source("fred", "FRED", held))}
    assert picked == {"rates": "fred:fred_public", "rate_history": "fred:fred_public"}


# A bare symbol in a source's widget.


def test_a_bare_vigix_in_tiingo_s_widget_finds_vigix_by_tiingo_s_own_symbol() -> None:
    # The master holds VIGIX by its FIGI and by `symbol:VIGIX@tiingo`, with
    # no ticker: a bare word is tried first as the widget's source's symbol.
    c, sidecar = client(Sidecar(others=("tiingo:daily",)))
    rows = json.loads(widget(c, "latest_prices/tiingo%3Adaily", "&instruments=VIGIX&raw=true").body)
    assert [(row["instrument"], row["price"], row["currency"]) for row in rows] == [("VIGIX", 248.6, "USD")]
    assert sidecar.identifiers[0] == ("symbol", "VIGIX", "tiingo")


def test_a_bare_eur_in_the_ecb_s_widget_is_still_the_currency() -> None:
    c, sidecar = client()
    rows = json.loads(widget(c, "latest_prices/ecb%3Aecb_fx", "&instruments=EUR&raw=true").body)
    assert {row["currency"] for row in rows} == {"USD", "GBP", "JPY"}
    assert all(row["instrument"] == "EUR" for row in rows)
    # Tried as the ECB's own symbol first, found as the currency after.
    assert sidecar.identifiers[:2] == [("symbol", "EUR", "ecb"), ("iso4217", "EUR", "")]


# A read tool for each widget.

#: Each source widget's read tool, and a dataset of the stand-in's whose
#: widget of that kind starts on its default.
TOOLS = [
    ("latest_prices", "read_source_latest_prices", "ecb:ecb_fx"),
    ("price_history", "read_source_price_history", "ecb:ecb_fx"),
    ("rates", "read_source_rates", "ny-fed:nyfed_rates"),
    ("rate_history", "read_source_rate_history", "ny-fed:nyfed_rates"),
    ("markets", "read_source_markets", "kitchen:all"),
    ("option_chain", "read_source_option_chain", "tradier:options"),
]


def _same(value):
    """A number as the widget's rows and the tool's answer each write it."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return Decimal(str(value))
    if isinstance(value, str):
        try:
            return Decimal(value)
        except ArithmeticError:
            return value
    return value


def _tool_row(row: dict) -> dict:
    out = {key: _same(value) for key, value in row.items()}
    if "percentiles" in out:
        out["percentiles"] = {each["percentile"]: _same(each["value"]) for each in row["percentiles"]}
    return out


def _widget_row(row: dict) -> dict:
    out = {key: _same(value) for key, value in row.items()}
    if "percentiles" in out:
        out["percentiles"] = {p: _same(v) for p, v in row["percentiles"].items()}
    return out


def assert_same_rows(answered: list[dict], shown: list[dict]) -> None:
    """The tool's rows are the widget's: each field the widget's row holds,
    with the same value; a field its row leaves out, the tool's is unset."""
    assert len(answered) == len(shown)
    for got, want in zip(answered, shown, strict=True):
        got, want = _tool_row(got), _widget_row(want)
        assert {key: got[key] for key in want} == want
        assert all(got[key] in (None, "") for key in set(got) - set(want))


@pytest.mark.parametrize(("kind", "tool", "dataset"), TOOLS)
def test_each_widget_s_read_tool_answers_its_rows_for_its_default(kind: str, tool: str, dataset: str) -> None:
    c, _ = client(Sidecar(others=("ny-fed:nyfed_rates", "kitchen:all", "tradier:options")))
    path = f"{kind}/{quote(dataset, safe='')}"
    for level in ("write", "read"):
        answered = c.call_tool(tool, {"dataset": dataset}, level=level)
        assert answered.status == 200, answered.json
        shown = json.loads(widget(c, path, "&raw=true", level=level).body)
        assert_same_rows(answered.data["rows"], shown)
        if shown:
            assert answered.data["note"] == ""
        else:
            # The same one line the widget shows.
            page = widget(c, path, level=level).text
            assert answered.data["note"] and f">{html.escape(answered.data['note'])}<" in page
    # The defaults of the rates and prices give rows; markets and the chain hold none here.
    if kind in ("latest_prices", "price_history", "rates", "rate_history"):
        assert answered.data["rows"]


def test_each_widget_s_read_tool_takes_its_instruments() -> None:
    c, _ = client(Sidecar(others=("tiingo:daily",)))
    answered = c.call_tool("read_source_latest_prices", {"dataset": "tiingo:daily", "instruments": "VIGIX"})
    assert [(row["instrument"], row["price"]) for row in answered.data["rows"]] == [("VIGIX", "248.60")]
    shown = json.loads(widget(c, "latest_prices/tiingo%3Adaily", "&instruments=VIGIX&raw=true").body)
    assert_same_rows(answered.data["rows"], shown)


def test_the_markets_tool_says_it_reads_event_contracts() -> None:
    from workspace.pages import pages

    tool = next(each for each in pages.tools if each.name == "read_source_markets")
    assert tool.description.lower().startswith("event contracts")


def test_a_widget_s_read_tool_is_refused_as_its_widget_is() -> None:
    c, _ = client(Sidecar(entitled=False))
    refused = c.call_tool("read_source_latest_prices", {"dataset": "ecb:ecb_fx"})
    assert refused.status == 422 and "not entitled to ecb:ecb_fx" in refused.json["detail"]
    assert c.call_tool("read_source_rates", {"dataset": "ecb:ecb_fx"}, roles=["reporting"]).status == 403
    # A dataset that declares no rate is read by no rates widget.
    c, _ = client()
    refused = c.call_tool("read_source_rates", {"dataset": "ecb:ecb_fx"})
    assert refused.status == 422 and "ecb:ecb_fx" in refused.json["detail"]
