"""Each source's app holds three or four widgets, chosen by the data types
its datasets declare, each reading one dataset by name (batch 11, §1)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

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


def test_a_source_declaring_price_bar_quote_and_trade_lists_exactly_those_four() -> None:
    shown = kinds_by_source(Sidecar(others=("coinbase:live",)))
    assert shown["Coinbase"] == ["latest_prices", "price_history", "quotes", "recent_trades"]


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


def test_each_widget_reads_its_one_dataset_by_name_and_says_which() -> None:
    c, sidecar = client(Sidecar(others=("coinbase:live",)))
    described = catalogue(c)["quotes__coinbase_live"]
    assert "coinbase:live" in described["name"] and "coinbase:live" in described["description"]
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
        (Listed("coinbase:live", "coinbase", "Coinbase", True, True, types=("meridian.v1.Quote",)),),
    )
    assert source_widgets.about(source).startswith("Coinbase's quotes")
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
