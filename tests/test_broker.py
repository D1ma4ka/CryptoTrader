from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D

import pytest

from signallab.broker import Broker, Costs, Intent, Quote, Rules
from signallab.broker_demo import encode, simulate
from signallab.events import LOCK_START
from signallab.fixture import DAY

RULES = Rules(D("1"), D("0.01"), D("1"), D("10"), D("5"))
COSTS = Costs(D("0.01"), D("0"), D("0.5"), timedelta(seconds=2), timedelta(seconds=5))


def at(t):
    return DAY + timedelta(seconds=t)


def broker(cash=1000, costs=COSTS):
    return Broker(D(cash), {"A": RULES, "B": RULES}, costs)


def quote(t, bid=100, volume=10, *, pair="A", delay=0, trading=True):
    return Quote(f"{pair}-{t}", pair, at(t), at(t + delay), D(bid), D(bid + 1), D(volume), trading)


def intent(t, side="buy", qty=2, stop=None, pair="A"):
    return Intent(f"{pair}-{t}-{side}", pair, at(t), side, D(qty), D(stop) if stop else None)


def test_hand_ledger_bid_ask_fees_and_partial():
    stream = [quote(0), intent(1), quote(2, delay=1), quote(3), quote(4, volume=1),
              quote(5, volume=2), quote(6, bid=102), quote(7, bid=110),
              intent(8, "sell"), quote(11, bid=108)]
    entries = list(broker().replay(stream))
    assert [row.status for row in entries] == [
        "marked", "queued", "marked", "marked", "no_liquidity",
        "partial", "filled", "marked", "queued", "filled"]
    assert all(row.cash == 1000 and row.equity == 1000 for row in entries[:5])
    first, second, marked, queued, exit_ = entries[5:]
    assert first.fill.order_at == at(3) and first.fill.fill_at == at(5)
    assert first.fill.quantity == first.balances[0].pending.remaining == 1
    assert (first.cash, first.equity) == (D("897.99"), D("997.99"))
    assert (second.cash, second.fees, second.equity) == (D("793.96"), D("2.04"), D("997.96"))
    assert marked.equity == queued.equity == D("1013.96")
    assert exit_.fill.fee == D("2.16")
    assert exit_.cash == exit_.equity == D("1007.80")
    assert exit_.fees == D("4.20") and exit_.balances[0].quantity == 0


def test_stop_gap_latency_and_slippage():
    result = simulate()
    assert encode(result) == encode(simulate())
    rows = result["entries"]
    assert rows[3]["fill"]["price"] == D("101.11")
    assert rows[5]["status"] == "stop_queued"
    assert rows[5]["balances"][0]["pending"]["intent"]["stop"] is None
    assert rows[6]["fill"] is None
    exit_ = rows[7]
    assert exit_["fill"]["price"] == D("89.91")
    assert exit_["fill"]["order_id"] == "stop:q5"
    assert exit_["fees"] == D("0.38204")
    assert exit_["cash"] == exit_["equity"] == D("977.21796")


def test_halt_and_late_exit():
    stream = [quote(0), intent(1), quote(4), intent(5, "sell"), quote(8, trading=False),
              quote(9, bid=80, delay=6), quote(16, bid=70)]
    entries = list(broker().replay(stream))
    for row in entries[4:6]:
        assert row.fill is None and row.balances[0].stale
        assert row.balances[0].quantity == 2 and row.balances[0].bid == 100
    assert entries[-1].fill.price == 70


def test_stale_gap_and_late_prices():
    rows = list(broker().replay([quote(0), intent(6), quote(7), intent(8), quote(15),
                                 quote(14, bid=999, delay=2)]))
    assert rows[1].status == "stale"
    assert rows[4].status == "gap_cancelled"
    assert rows[5].status == "late_or_tied" and rows[5].balances[0].bid == 100
    assert rows[-1].cash == 1000
    assert list(broker().replay([quote(0), intent(0)]))[-1].status == "stale"


def test_rejections_do_not_create_trades():
    stream = [quote(0), intent(1, qty="1.5"), intent(2, "sell"), intent(3, qty=10),
              intent(4, stop=101), intent(5), intent(6), quote(7), intent(8), quote(11, bid=600)]
    entries = list(broker().replay(stream))
    assert [row.status for row in entries] == [
        "marked", "invalid_lot", "insufficient_position", "insufficient_cash", "invalid_stop",
        "queued", "busy", "gap_cancelled", "queued", "insufficient_cash"]
    assert all(row.cash == 1000 and not row.fill for row in entries)
    assert list(broker().replay([quote(0, bid=1), intent(1)]))[-1].status == "min_notional"


def test_no_overdraft_with_competing_pairs():
    stream = [quote(0), quote(0, pair="B"), intent(1), intent(1, pair="B"),
              quote(4), quote(4, pair="B"), quote(5, bid=105)]
    entries = list(broker(300).replay(stream))
    assert entries[5].status == "insufficient_cash"
    assert entries[6].equity == D("305.98")
    assert [item.quantity for item in entries[-1].balances] == [2, 0]


def test_duplicate_ids_and_clock():
    instance = broker()
    stream = [quote(0), intent(1), quote(4)]
    result = list(instance.replay(stream * 2))
    assert len(result) == 3 and result[-1].fees == D("2.02")
    with pytest.raises(ValueError, match="Конфликт"):
        instance.on_event(quote(4, bid=200))
    with pytest.raises(ValueError):
        instance.on_event(quote(2))
    with pytest.raises(PermissionError):
        instance.on_event(replace(intent(6), decision_at=LOCK_START - timedelta(seconds=1),
                                  side="sell"))
    with pytest.raises(PermissionError):
        replace(quote(5), available_at=LOCK_START)
    with pytest.raises(ValueError):
        replace(quote(5), ask=D("NaN"))


@pytest.mark.parametrize("cut", [1, 3, 5, 6, 8])
def test_broker_prefix_and_stream_equivalence(cut):
    stream = [quote(0), intent(1, stop=96), quote(3), quote(4, volume=2),
              quote(5), quote(6, bid=94), quote(8, bid=90), quote(10, bid=80)]
    expected = list(broker().replay(stream))
    live = broker()
    assert [live.on_event(item) for item in stream] == expected
    prefix = stream[:cut]
    changed = [replace(e, bid=D(41), ask=D(42)) if isinstance(e, Quote) else e
               for e in stream[cut:]]
    for variant in (prefix, prefix + changed, stream + [quote(11)]):
        assert list(broker().replay(variant))[:cut] == expected[:cut]


def test_stop_does_not_postpone_full_exit():
    stream = [quote(0), intent(1, stop=95), quote(4), intent(5, "sell"),
              quote(6, bid=94), quote(8, bid=90)]
    rows = list(broker().replay(stream))
    assert rows[-1].fill.order_id == "A-5-sell"
    assert rows[-1].fill.order_at == at(7)


def test_quote_tick_and_stop_at_locked_boundary():
    with pytest.raises(ValueError, match="тику"):
        broker().on_event(replace(quote(0), bid=D("99.999")))
    start = LOCK_START - timedelta(seconds=6)
    events = [replace(quote(0), event_at=start, available_at=start),
              replace(intent(1, stop=95), decision_at=start + timedelta(seconds=1))]
    for i, bid in [(4, 100), (5, 90)]:
        t = start + timedelta(seconds=i)
        events.append(replace(quote(i, bid=bid), available_at=t, event_at=t))
    row = list(broker().replay(events))[-1]
    assert row.status == "stop_blocked_window"
    assert row.balances[0].pending is None and row.equity == D("975.98")


def test_future_news_cannot_change_execution_prefix():
    from signallab.events import Candle, News
    from signallab.fixture import PAIRS, TICKS, load_day
    from signallab.replay import replay

    def execute(records):
        decision = next(replay(records, [TICKS[0]], (PAIRS[0],)))
        at_decision = decision.snapshot.decision_at
        q = replace(quote(0), event_at=at_decision - timedelta(seconds=1),
                    available_at=at_decision - timedelta(seconds=1))
        events = [q]
        if decision.signal.direction == "рост":
            events.append(replace(intent(1), decision_at=at_decision))
        later = at_decision + timedelta(seconds=3)
        events.append(replace(quote(4), event_at=later, available_at=later))
        return list(broker().replay(events))

    records, _ = load_day()
    expected = execute(records)
    assert expected[-1].fill is not None
    changed = []
    for record in records:
        if record.available_at > TICKS[0]:
            if isinstance(record, News):
                record = replace(record, tone=-1)
            if isinstance(record, Candle):
                record = replace(record, close=1)
        changed.append(record)
    assert execute(changed) == execute([e for e in records if e.available_at < TICKS[0]]) == expected
