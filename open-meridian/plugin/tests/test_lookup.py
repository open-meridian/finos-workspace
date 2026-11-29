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

from standin import EQUITY, Sidecar  # noqa: E402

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
    ("nothing found", "ZZZ", 1, 1, []),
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
