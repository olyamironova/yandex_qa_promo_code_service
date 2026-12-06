import unittest
from datetime import timedelta
from decimal import Decimal as D
from promo.core import calculate, validate, Error
from tests.helpers import NOW, promo

class UnitTests(unittest.TestCase):
    def test_U1_percent_uses_current_amount(self):
        self.assertEqual(calculate('PERCENT', D('10'), D('900')), (D('90.00'), D('810.00')))

    def test_U2_fixed_and_zero_floor(self):
        for value, expected in [('100', ('100.00', '900.00')),
                                ('1000', ('1000.00', '0.00')),
                                ('1500', ('1000.00', '0.00'))]:
            with self.subTest(value=value):
                self.assertEqual(calculate('FIXED', D(value), D('1000')), tuple(map(D, expected)))

    def test_U3_period_boundaries(self):
        p = promo()
        for now, ok in [(NOW-timedelta(microseconds=1), False), (NOW, True),
                        (p.ends_at-timedelta(microseconds=1), True), (p.ends_at, False)]:
            with self.subTest(now=now):
                if ok:
                    validate(p, D('1000'), False, now)
                else:
                    with self.assertRaises(Error) as e: validate(p, D('1000'), False, now)
                    self.assertEqual(e.exception.code, 'OUTSIDE_PERIOD')

    def test_U4_minimum_boundaries(self):
        for amount, ok in [('999.99', False), ('1000.00', True), ('1000.01', True)]:
            with self.subTest(amount=amount):
                if ok: validate(promo(), D(amount), False, NOW)
                else:
                    with self.assertRaises(Error) as e: validate(promo(), D(amount), False, NOW)
                    self.assertEqual(e.exception.code, 'BELOW_MINIMUM')

    def test_U5_compatibility_truth_table(self):
        for incompatible in [False, True]:
            for has_discount in [False, True]:
                with self.subTest(incompatible=incompatible, has_discount=has_discount):
                    if incompatible and has_discount:
                        with self.assertRaises(Error) as e:
                            validate(promo(incompatible=incompatible), D('1000'), has_discount, NOW)
                        self.assertEqual(e.exception.code, 'INCOMPATIBLE_DISCOUNT')
                    else: validate(promo(incompatible=incompatible), D('1000'), has_discount, NOW)

    def test_U6_decimal_rounding(self):
        self.assertEqual(calculate('PERCENT', D('10'), D('10.05')), (D('1.01'), D('9.04')))

    def test_U7_invalid_configuration(self):
        for changes in [dict(kind='OTHER'), dict(value=D('-1')), dict(value=D('NaN')),
                        dict(value=D('101')), dict(usage_limit=-1), dict(ends_at=NOW),
                        dict(minimum=D('-1')), dict(starts_at=NOW.replace(tzinfo=None)),
                        dict(once_per_user='false'), dict(usage_limit=True),
                        dict(kind='FIXED', value=D('1.001'))]:
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError): promo(**changes)

    def test_U8_zero_amount_and_percent_extremes(self):
        for kind, value, amount, expected in [('PERCENT','0','1000',('0','1000')),
                ('PERCENT','100','1000',('1000','0')), ('FIXED','100','0',('0','0'))]:
            with self.subTest(kind=kind, value=value):
                self.assertEqual(calculate(kind,D(value),D(amount)), tuple(map(D,expected)))
