"""How long the instrument lookup takes, against a stand-in whose master
reads each take a fixed time, as a deployment's do over the network.

Each query shape is held to the master calls it makes and to the rounds of
calls it waits on: a pair's two codes are read side by side, so a pair waits
on two rounds, as a single code does, not on four. Measured before the fix
with 50 ms a call: a code, a FIGI, an ISIN or a ticker made two calls in
about 100 ms, an instrument's ID one call in about 50 ms, and a pair four
calls in about 200 ms. The page and the read tool answer the same records,
in the same order, as before."""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from standin import EQUITY, SHARE, Sidecar  # noqa: E402

from workspace.lake import Lake  # noqa: E402

#: Each master call here waits this long: long enough that a round more or
#: less is told apart from the scheduler's own jitter.
DELAY = 0.2

#: (shape, asked, the master calls it may make, the rounds it may wait on,
#: the instruments it finds).
SHAPES = [
    ("code", "EUR", 2, 2, ["INS-EUR"]),
    ("pair", "EUR/USD", 4, 2, ["INS-EUR", "INS-USD"]),
    ("pair with a space", "eur usd", 4, 2, ["INS-EUR", "INS-USD"]),
    ("FIGI", "BBG000ACME01", 2, 2, [EQUITY]),
    ("ISIN", "US0000ACME07", 2, 2, [EQUITY]),
    ("instrument ID", "INS-EUR", 1, 1, ["INS-EUR"]),
    ("ticker", "ACME", 2, 2, [EQUITY]),
    ("instrument ID, a lower-case UUID", SHARE, 1, 1, [SHARE]),
    ("share-class FIGI", "BBG001S5S399", 3, 3, [SHARE]),
    ("three-letter ticker", "ibm", 3, 3, [SHARE]),
    # A code, a ticker and the entitled datasets, then a symbol at the one
    # source listed: the symbols are read side by side.
    ("nothing found", "ZZZ", 4, 4, []),
]


@pytest.mark.parametrize(("shape", "asked", "calls", "rounds", "found"), SHAPES, ids=[s[0] for s in SHAPES])
def test_a_lookup_makes_its_calls_in_the_rounds_it_needs(shape, asked, calls, rounds, found) -> None:
    sidecar = Sidecar(master_delay=DELAY)
    lake = sidecar.bind(Lake())
    started = time.perf_counter()
    records = asyncio.run(lake.lookup(asked))
    took = time.perf_counter() - started
    assert [each.instrument_id for each in records] == found
    assert len(sidecar.read) <= calls, (shape, sidecar.read)
    # Within half a call of the rounds it needs: a round more is a call's
    # whole wait more.
    assert took < (rounds + 0.5) * DELAY, f"{shape}: {took * 1000:.0f} ms for {rounds} rounds"


def test_a_pair_answers_its_records_in_the_order_asked() -> None:
    lake = Sidecar(master_delay=DELAY).bind(Lake())
    records = asyncio.run(lake.lookup("USD/EUR"))
    assert [(each.asked, each.instrument_id) for each in records] == [("USD", "INS-USD"), ("EUR", "INS-EUR")]


def test_an_instrument_id_is_read_as_typed() -> None:
    """An ID a platform mints is a lower-case UUID with hyphens: the lookup
    reads the record by the ID as typed, never upper-cased, and asks the
    master for no identifier."""
    sidecar = Sidecar()
    records = asyncio.run(sidecar.bind(Lake()).lookup(f" {SHARE} "))
    assert [(each.asked, each.instrument_id) for each in records] == [(SHARE, SHARE)]
    assert sidecar.read == ["ResolveInstrument"] and sidecar.identifiers == []


def test_a_three_letter_word_no_currency_names_is_looked_up_as_a_ticker() -> None:
    sidecar = Sidecar()
    lake = sidecar.bind(Lake())
    records = asyncio.run(lake.lookup("IBM"))
    assert [(each.asked, each.instrument_id) for each in records] == [("IBM", SHARE)]
    assert sidecar.identifiers == [("iso4217", "IBM", ""), ("ticker", "IBM", "")]
    assert [each.instrument_id for each in asyncio.run(lake.lookup("EUR"))] == ["INS-EUR"]


def test_a_figi_is_found_as_a_share_class_figi_too() -> None:
    sidecar = Sidecar()
    records = asyncio.run(sidecar.bind(Lake()).lookup("BBG001S5S399"))
    assert [each.instrument_id for each in records] == [SHARE]
    assert sidecar.identifiers == [("figi", "BBG001S5S399", ""), ("share_class_figi", "BBG001S5S399", "")]


def test_a_word_no_ticker_names_is_found_by_its_symbol_at_a_source_the_plugin_reads() -> None:
    """TQQQ's record carries no ticker, only its FIGI and its source's own
    symbol: the lookup tries the word as each entitled source's symbol."""
    sidecar = Sidecar(others=("alpaca:daily",))
    records = asyncio.run(sidecar.bind(Lake()).lookup("tqqq"))
    assert [(each.asked, each.instrument_id, each.description) for each in records] == [
        ("TQQQ", "INS-TQQQ", "ProShares UltraPro QQQ")
    ]
    assert sidecar.identifiers[0] == ("ticker", "TQQQ", "")
    assert sorted(sidecar.identifiers[1:]) == [("symbol", "TQQQ", "alpaca"), ("symbol", "TQQQ", "ecb")]
    # With no source of its symbol entitled, the word names nothing.
    assert asyncio.run(Sidecar().bind(Lake()).lookup("TQQQ")) == []
