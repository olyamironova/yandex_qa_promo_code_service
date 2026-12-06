from datetime import datetime, timezone
from decimal import Decimal
from promo.core import Promo, Pricing, Store, Service

NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)

def promo(**changes):
    values = dict(code='SAVE10', kind='PERCENT', value=Decimal('10'),
                  starts_at=NOW, ends_at=NOW.replace(hour=13), minimum=Decimal('1000'),
                  usage_limit=None, once_per_user=False, incompatible=False)
    values.update(changes)
    return Promo(**values)

class FakePricing:
    def __init__(self, amount='1000.00', has_discount=False):
        self.amount, self.has_discount = amount, has_discount
        self.calls = []
        self.error = None

    def get(self, order_id, user_id):
        self.calls.append((order_id, user_id))
        if self.error:
            raise self.error
        return Pricing(order_id, Decimal(self.amount), self.has_discount)

class MemoryStore(Store):
    """Real SQLite semantics with an in-memory database for API tests."""
    def __init__(self):
        super().__init__(' :memory:'.strip())

def fixture(**changes):
    store = MemoryStore()
    store.add(promo(**changes))
    pricing = FakePricing()
    return store, pricing, Service(store, pricing, lambda: NOW)
