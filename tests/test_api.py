import unittest
from datetime import timedelta
from promo.core import Error
from tests.helpers import fixture, NOW

class ApiTests(unittest.TestCase):
    def setUp(self): self.store, self.pricing, self.service = fixture()
    def tearDown(self): self.store.close()
    def apply(self, user='u1', code='SAVE10'):
        return self.service.apply(code, user, 'o1')
    def counts(self): return self.store.stats('SAVE10')

    def test_A1_success_result_and_effects(self):
        self.assertEqual(self.apply(), dict(original_amount='1000.00', discount='100.00', final_amount='900.00'))
        self.assertEqual(self.counts(), (1, 1))
        self.assertEqual(self.pricing.calls, [('o1','u1')])

    def test_A2_incompatible_has_no_effect(self):
        self.store.close(); self.store, self.pricing, self.service = fixture(incompatible=True)
        self.pricing.has_discount = True
        with self.assertRaises(Error) as e: self.apply()
        self.assertEqual(e.exception.code, 'INCOMPATIBLE_DISCOUNT')
        self.assertEqual(self.counts(), (0,0))

    def test_A3_last_global_use_then_rejection(self):
        self.store.close(); self.store, self.pricing, self.service = fixture(usage_limit=1)
        self.apply()
        with self.assertRaises(Error) as e: self.apply('u2')
        self.assertEqual(e.exception.code, 'LIMIT_EXHAUSTED')
        self.assertEqual(self.counts(), (1,1))

    def test_A4_once_per_user(self):
        self.store.close(); self.store, self.pricing, self.service = fixture(once_per_user=True)
        self.apply()
        with self.assertRaises(Error) as e: self.apply()
        self.assertEqual(e.exception.code, 'ALREADY_USED')
        self.assertEqual(self.counts(), (1,1))
        self.apply('u2'); self.assertEqual(self.counts(), (2,2))

    def test_A5_unlimited_and_repeat_allowed(self):
        for _ in range(3): self.apply()
        self.assertEqual(self.counts(), (3,3))

    def test_A6_failures_do_not_consume(self):
        for reason in ['BELOW_MINIMUM','OUTSIDE_PERIOD','PRICING_UNAVAILABLE']:
            with self.subTest(reason=reason):
                self.pricing.amount = '999.99' if reason == 'BELOW_MINIMUM' else '1000'
                self.service.clock = lambda: NOW+timedelta(days=1) if reason == 'OUTSIDE_PERIOD' else NOW
                self.pricing.error = Error('PRICING_UNAVAILABLE',502) if reason == 'PRICING_UNAVAILABLE' else None
                with self.assertRaises(Error) as e: self.apply()
                self.assertEqual(e.exception.code, reason)
                self.assertEqual(self.counts(), (0,0))

    def test_A7_unknown_and_invalid_identifiers(self):
        with self.assertRaises(Error) as e: self.apply(code='UNKNOWN')
        self.assertEqual(e.exception.code, 'PROMO_NOT_FOUND')
        for value in ['', ' ', None, 1]:
            with self.subTest(value=value):
                with self.assertRaises(Error) as e: self.apply(code=value)
                self.assertEqual(e.exception.code, 'INVALID_REQUEST')
        self.assertEqual(self.pricing.calls, [])
        self.assertEqual(self.counts(), (0,0))

    def test_A8_zero_limit(self):
        self.store.close(); self.store, self.pricing, self.service = fixture(usage_limit=0)
        with self.assertRaises(Error) as e: self.apply()
        self.assertEqual(e.exception.code, 'LIMIT_EXHAUSTED')
        self.assertEqual(self.counts(), (0,0))

    def test_A9_storage_failure_rolls_back(self):
        self.store.connection.execute("CREATE TRIGGER reject_use BEFORE INSERT ON uses BEGIN SELECT RAISE(ABORT, 'test failure'); END")
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError): self.apply()
        self.assertEqual(self.counts(), (0,0))

    def test_A10_identifier_length_boundary(self):
        for field in ['code', 'user_id', 'order_id']:
            with self.subTest(field=field):
                args = dict(code='SAVE10', user_id='u1', order_id='o1')
                args[field] = args[field] * 201
                with self.assertRaises(Error) as e: self.service.apply(**args)
                self.assertEqual(e.exception.code, 'INVALID_REQUEST')
        self.assertEqual(self.pricing.calls, [])
        self.assertEqual(self.counts(), (0,0))
        # ровно 200 символов проходит проверку формы
        with self.assertRaises(Error) as e: self.apply(code='X' * 200)
        self.assertEqual(e.exception.code, 'PROMO_NOT_FOUND')
        self.assertEqual(self.apply(user='u' * 200)['final_amount'], '900.00')
        self.assertEqual(self.counts(), (1,1))
