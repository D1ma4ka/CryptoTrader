"""Виртуальный спот. Один обработчик для последовательности и отдельных событий."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, localcontext

from .events import check_instant, check_interval

ZERO = Decimal(0)
ONE = Decimal(1)


def amount(value, *, zero=False):
    if (type(value) is not Decimal or not value.is_finite() or value < 0
            or (not zero and value == 0) or value.adjusted() > 19 or value.as_tuple().exponent < -18):
        raise ValueError("Ожидается конечное значение Decimal с допустимой точностью")


@dataclass(frozen=True, slots=True)
class Rules:
    lot: Decimal
    tick: Decimal
    min_qty: Decimal
    max_qty: Decimal
    min_notional: Decimal

    def __post_init__(self):
        for value in (self.lot, self.tick, self.min_qty, self.max_qty):
            amount(value)
        amount(self.min_notional, zero=True)
        if self.min_qty > self.max_qty:
            raise ValueError("Границы объёма перепутаны")


@dataclass(frozen=True, slots=True)
class Costs:
    fee: Decimal
    slippage: Decimal
    participation: Decimal
    latency: timedelta
    max_age: timedelta

    def __post_init__(self):
        for value in (self.fee, self.slippage):
            amount(value, zero=True)
            if value >= ONE:
                raise ValueError("Ставка должна быть меньше единицы")
        amount(self.participation)
        if self.participation > ONE or min(self.latency, self.max_age) <= timedelta():
            raise ValueError("Проверьте участие и интервалы")


@dataclass(frozen=True, slots=True)
class Quote:
    id: str
    pair: str
    event_at: datetime
    available_at: datetime
    bid: Decimal
    ask: Decimal
    volume: Decimal
    trading: bool = True

    def __post_init__(self):
        check_instant(self.event_at)
        check_instant(self.available_at)
        amount(self.bid)
        amount(self.ask)
        amount(self.volume, zero=True)
        if self.event_at > self.available_at or self.bid > self.ask or type(self.trading) is not bool:
            raise ValueError("Неверная котировка")
        if self.event_at < self.available_at:
            check_interval(self.event_at, self.available_at)


@dataclass(frozen=True, slots=True)
class Intent:
    id: str
    pair: str
    decision_at: datetime
    side: str
    quantity: Decimal
    stop: Decimal | None = None

    def __post_init__(self):
        check_instant(self.decision_at)
        amount(self.quantity)
        if self.side not in ("buy", "sell"):
            raise ValueError("Неизвестная сторона")
        if self.stop is not None:
            amount(self.stop)
            if self.side != "buy":
                raise ValueError("Стоп задаётся при входе")


@dataclass(frozen=True, slots=True)
class Order:
    intent: Intent
    order_at: datetime
    remaining: Decimal


@dataclass(frozen=True, slots=True)
class Fill:
    order_id: str
    pair: str
    side: str
    order_at: datetime
    fill_at: datetime
    price: Decimal
    quantity: Decimal
    fee: Decimal


@dataclass(frozen=True, slots=True)
class Balance:
    pair: str
    quantity: Decimal
    bid: Decimal | None
    stale: bool
    stop: Decimal | None
    pending: Order | None


@dataclass(frozen=True, slots=True)
class Entry:
    event: Quote | Intent
    status: str
    fill: Fill | None
    cash: Decimal
    fees: Decimal
    balances: tuple[Balance, ...]
    equity: Decimal


@dataclass(slots=True)
class _Book:
    rules: Rules
    quantity: Decimal = ZERO
    mark: Quote | None = None
    last_event: datetime | None = None
    halted: bool = False
    stop: Decimal | None = None
    pending: Order | None = None


def round_step(value, step, rounding=ROUND_FLOOR):
    return (value / step).to_integral_value(rounding=rounding) * step


class Broker:
    def __init__(self, cash: Decimal, rules: dict[str, Rules], costs: Costs):
        amount(cash)
        self.cash = self.equity = cash
        self.costs = costs
        self.fees = ZERO
        self._books = {pair: _Book(rules[pair]) for pair in sorted(rules)}
        self._seen = {}
        self._time = None

    def cancel_pending(self, pair: str):
        """Отмена локальной заявки при разрыве наблюдения, без изменения остатков."""
        self._books[pair].pending = None

    def replay(self, events):
        for event in events:
            entry = self.on_event(event)
            if entry is not None:
                yield entry

    def on_event(self, event: Quote | Intent) -> Entry | None:
        if type(event) not in (Quote, Intent) or not event.id or event.id.startswith("stop:"):
            raise ValueError("Некорректное событие или зарезервированный ID")
        key = (type(event), event.id)
        if key in self._seen:
            if self._seen[key] != event:
                raise ValueError("Конфликт ID")
            return None
        at = event.available_at if isinstance(event, Quote) else event.decision_at
        if self._time is not None and at != self._time:
            check_interval(self._time, at)
        book = self._books.get(event.pair)
        with localcontext() as ctx:
            ctx.prec = 100
            if book is None:
                status, fill = "unknown_pair", None
            elif isinstance(event, Intent):
                status, fill = self._submit(book, event), None
            else:
                status, fill = self._quote(book, event)
            balances = tuple(
                Balance(pair, b.quantity, b.mark.bid if b.mark else None,
                        self._stale(b, at), b.stop, b.pending)
                for pair, b in self._books.items()
            )
            # Независимая сверка с накопленными изменениями оценки и расходами.
            value = self.cash + sum(b.quantity * (b.bid or ZERO) for b in balances)
            if self.cash < 0 or any(b.quantity < 0 for b in balances) or value != self.equity:
                raise ArithmeticError("Нарушена сверка портфеля")
            self._seen[key] = event
            self._time = at
            return Entry(event, status, fill, self.cash, self.fees, balances, value)

    def _stale(self, book, at):
        return book.halted or book.mark is None or at - book.mark.event_at > self.costs.max_age

    def _price(self, quote, rules, side):
        if side == "buy":
            return round_step(quote.ask * (ONE + self.costs.slippage), rules.tick, ROUND_CEILING)
        return round_step(quote.bid * (ONE - self.costs.slippage), rules.tick)

    def _submit(self, book, intent):
        qty, rules, at = intent.quantity, book.rules, intent.decision_at
        if book.pending:
            return "busy"
        if qty % rules.lot or not rules.min_qty <= qty <= rules.max_qty:
            return "invalid_lot"
        if intent.side == "buy":
            if self._stale(book, at) or book.mark.available_at >= at:
                return "stale"
            if book.quantity:
                return "already_long"
            if intent.stop is not None and (intent.stop >= book.mark.bid or intent.stop % rules.tick):
                return "invalid_stop"
        elif qty > book.quantity:
            return "insufficient_position"
        price = self._price(book.mark, rules, intent.side)
        if price <= 0 or qty * price < rules.min_notional:
            return "min_notional"
        if intent.side == "buy" and qty * price * (ONE + self.costs.fee) > self.cash:
            return "insufficient_cash"
        arrival = at + self.costs.latency
        check_interval(at, arrival)
        check_instant(arrival)
        book.pending = Order(intent, arrival, qty)
        return "queued"

    def _quote(self, book, q):
        if q.bid % book.rules.tick or q.ask % book.rules.tick:
            raise ValueError("Цена не кратна тику")
        if book.last_event is not None and q.event_at <= book.last_event:
            return "late_or_tied", None
        gap = self._stale(book, q.available_at)
        delayed = q.available_at - q.event_at > self.costs.max_age
        entering = book.pending is not None and book.pending.intent.side == "buy"
        cancel = entering and (gap or delayed or not q.trading)
        if cancel:
            book.pending = None
        book.last_event = q.event_at
        book.halted = not q.trading
        if delayed or book.halted:
            return ("halted" if book.halted else "delayed"), None
        if book.mark:
            self.equity += book.quantity * (q.bid - book.mark.bid)
        book.mark = q
        status, fill = ("gap_cancelled" if cancel else "marked"), None
        order = book.pending
        if order and q.event_at > order.order_at:
            status, fill = self._execute(book, q, order)
        # Только наблюдаемый bid. Стоп порождает новое решение с полной задержкой.
        if book.quantity and book.stop is not None and q.bid <= book.stop:
            if (book.pending and book.pending.intent.side == "sell"
                    and book.pending.remaining == book.quantity):
                return status, fill  # уже отправлен полный выход, не сбрасываем задержку
            stop = Intent(f"stop:{q.id}", q.pair, q.available_at, "sell", book.quantity)
            book.pending = None
            try:
                status = "stop_" + self._submit(book, stop)
            except PermissionError:
                status = "stop_blocked_window"
            if book.pending:
                book.stop = None
        return status, fill

    def _execute(self, book, q, order):
        rules, intent = book.rules, order.intent
        qty = min(order.remaining, round_step(q.volume * self.costs.participation, rules.lot))
        if not qty:
            return "no_liquidity", None
        price = self._price(q, rules, intent.side)
        if price <= 0 or (order.remaining == intent.quantity
                          and price * intent.quantity < rules.min_notional):
            book.pending = None
            return "min_notional", None
        total = price * qty
        fee = total * self.costs.fee
        if intent.side == "buy" and total + fee > self.cash:
            book.pending = None
            return "insufficient_cash", None
        signed = qty if intent.side == "buy" else -qty
        self.cash -= signed * price + fee
        book.quantity += signed
        self.fees += fee
        self.equity += signed * (q.bid - price) - fee
        if intent.side == "buy":
            book.stop = intent.stop
        elif not book.quantity:
            book.stop = None
        left = order.remaining - qty
        book.pending = replace(order, remaining=left) if left else None
        fill = Fill(intent.id, q.pair, intent.side, order.order_at, q.event_at, price, qty, fee)
        return ("partial" if left else "filled"), fill
