"""Discount policy and transactional application service; no network dependency."""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import json
import sqlite3
import threading
from typing import Callable, Protocol

CENT = Decimal('0.01')

class Error(Exception):
    def __init__(self, code: str, status: int = 409):
        super().__init__(code)
        self.code, self.status = code, status


def valid_money(value: Decimal) -> bool:
    return (isinstance(value, Decimal) and value.is_finite() and
            Decimal('0') <= value <= Decimal('999999999999.99') and value == value.quantize(CENT))


@dataclass(frozen=True)
class Promo:
    code: str
    kind: str
    value: Decimal
    starts_at: datetime
    ends_at: datetime
    minimum: Decimal
    usage_limit: int | None = None
    once_per_user: bool = False
    incompatible: bool = False

    def __post_init__(self):
        if not isinstance(self.code, str) or not self.code.strip():
            raise ValueError('Nonempty code required')
        if self.kind not in ('PERCENT', 'FIXED'):
            raise ValueError('Unknown discount kind')
        if not isinstance(self.value, Decimal) or not self.value.is_finite() or self.value < 0:
            raise ValueError('Invalid discount value')
        if self.kind == 'PERCENT' and self.value > 100:
            raise ValueError('Percent must be in [0,100]')
        if self.kind == 'FIXED' and not valid_money(self.value):
            raise ValueError('Invalid fixed amount')
        if not valid_money(self.minimum):
            raise ValueError('Invalid minimum')
        if (self.starts_at.utcoffset() is None or self.ends_at.utcoffset() is None or
                self.starts_at >= self.ends_at):
            raise ValueError('Timezone-aware increasing interval required')
        if self.usage_limit is not None and (type(self.usage_limit) is not int or self.usage_limit < 0):
            raise ValueError('Invalid limit')
        if type(self.once_per_user) is not bool or type(self.incompatible) is not bool:
            raise ValueError('Boolean flags required')


@dataclass(frozen=True)
class Pricing:
    order_id: str
    amount: Decimal
    has_discount: bool


class PricingPort(Protocol):
    def get(self, order_id: str, user_id: str) -> Pricing: ...


def calculate(kind: str, value: Decimal, amount: Decimal) -> tuple[Decimal, Decimal]:
    """Return actual discount and total rounded to cents using ROUND_HALF_UP."""
    if not valid_money(amount):
        raise ValueError('Invalid order amount')
    if kind == 'PERCENT':
        raw = (amount * value / 100).quantize(CENT, rounding=ROUND_HALF_UP)
    elif kind == 'FIXED':
        raw = value
    else:
        raise ValueError('Unknown kind')
    discount = min(raw, amount).quantize(CENT)
    return discount, (amount - discount).quantize(CENT)


def validate(promo: Promo, amount: Decimal, has_discount: bool, now: datetime) -> None:
    if not promo.starts_at <= now < promo.ends_at:
        raise Error('OUTSIDE_PERIOD')
    if amount < promo.minimum:
        raise Error('BELOW_MINIMUM')
    if promo.incompatible and has_discount:
        raise Error('INCOMPATIBLE_DISCOUNT')


class Store:
    """One SQLite connection per service; writes and counters share a transaction."""
    def __init__(self, path: str):
        self.connection = sqlite3.connect(path, isolation_level=None, check_same_thread=False, timeout=5)
        self.lock = threading.RLock()
        self.connection.executescript('''
            CREATE TABLE IF NOT EXISTS promos (
                code TEXT PRIMARY KEY, payload TEXT NOT NULL, used INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS uses (
                id INTEGER PRIMARY KEY, code TEXT NOT NULL, user_id TEXT NOT NULL,
                order_id TEXT NOT NULL, original TEXT NOT NULL, discount TEXT NOT NULL,
                final TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS use_lookup ON uses(code, user_id);
        ''')

    def add(self, promo: Promo) -> None:
        values = {**vars(promo), 'value': str(promo.value), 'minimum': str(promo.minimum),
                  'starts_at': promo.starts_at.isoformat(), 'ends_at': promo.ends_at.isoformat()}
        with self.lock:
            self.connection.execute('INSERT INTO promos(code,payload) VALUES (?,?)',
                                    (promo.code, json.dumps(values)))

    def get(self, code: str) -> Promo:
        row = self.connection.execute('SELECT payload FROM promos WHERE code=?', (code,)).fetchone()
        if row is None:
            raise Error('PROMO_NOT_FOUND', 404)
        values = json.loads(row[0])
        for field in ('value', 'minimum'): values[field] = Decimal(values[field])
        for field in ('starts_at', 'ends_at'): values[field] = datetime.fromisoformat(values[field])
        return Promo(**values)

    def stats(self, code: str) -> tuple[int, int]:
        with self.lock:
            return (self.connection.execute('SELECT used FROM promos WHERE code=?', (code,)).fetchone()[0],
                    self.connection.execute('SELECT COUNT(*) FROM uses WHERE code=?', (code,)).fetchone()[0])

    def close(self) -> None:
        self.connection.close()


class Service:
    def __init__(self, store: Store, pricing: PricingPort, clock: Callable[[], datetime]):
        self.store, self.pricing, self.clock = store, pricing, clock

    def apply(self, code: str, user_id: str, order_id: str) -> dict[str, str]:
        for value in (code, user_id, order_id):
            if not isinstance(value, str) or not value.strip() or len(value) > 200:
                raise Error('INVALID_REQUEST', 400)
        with self.store.lock:
            self.store.get(code)
        pricing = self.pricing.get(order_id, user_id)
        if pricing.order_id != order_id or not valid_money(pricing.amount) or type(pricing.has_discount) is not bool:
            raise Error('PRICING_BAD_RESPONSE', 502)
        with self.store.lock:
            db = self.store.connection
            db.execute('BEGIN IMMEDIATE')
            try:
                promo = self.store.get(code)
                validate(promo, pricing.amount, pricing.has_discount, self.clock())
                used = db.execute('SELECT used FROM promos WHERE code=?', (code,)).fetchone()[0]
                if promo.usage_limit is not None and used >= promo.usage_limit:
                    raise Error('LIMIT_EXHAUSTED')
                if promo.once_per_user and db.execute(
                        'SELECT 1 FROM uses WHERE code=? AND user_id=?', (code,user_id)).fetchone():
                    raise Error('ALREADY_USED')
                discount, final = calculate(promo.kind, promo.value, pricing.amount)
                result = dict(original_amount=f'{pricing.amount:.2f}', discount=f'{discount:.2f}', final_amount=f'{final:.2f}')
                db.execute('UPDATE promos SET used=used+1 WHERE code=?', (code,))
                db.execute('INSERT INTO uses(code,user_id,order_id,original,discount,final) VALUES (?,?,?,?,?,?)',
                           (code, user_id, order_id, result['original_amount'], result['discount'], result['final_amount']))
                db.execute('COMMIT')
                return result
            except Exception:
                db.execute('ROLLBACK')
                raise
