import unittest
from decimal import Decimal
from promo.core import Error
from promo.http import PricingAdapter
from tests.http_stub import PricingStub, running_server

class ContractTests(unittest.TestCase):
    def setUp(self):
        self.stub = PricingStub()
        self.ctx = running_server(self.stub.handler())
        self.url = self.ctx.__enter__()
        self.addCleanup(self.ctx.__exit__, None,None,None)
        self.adapter = PricingAdapter(self.url, timeout=0.1)

    def assert_bad(self, code='PRICING_BAD_RESPONSE', status=502):
        with self.assertRaises(Error) as e: self.adapter.get('o1','u1')
        self.assertEqual((e.exception.code,e.exception.status),(code,status))

    def test_C1_request_identifiers_and_encoding(self):
        self.stub.body['order_id'] = 'o/1'
        self.adapter.get('o/1','u 1&x')
        self.assertEqual(self.stub.calls, [('GET','/orders/o%2F1/pricing?user_id=u+1%26x','application/json')])

    def test_C2_success_and_extra_fields(self):
        self.stub.body['extra'] = 'ignored'
        value = self.adapter.get('o1','u1')
        self.assertEqual((value.order_id,value.amount,value.has_discount), ('o1',Decimal('1000'),False))

    def test_C3_required_fields(self):
        for field in ['order_id','current_amount','has_discount']:
            with self.subTest(field=field):
                body = dict(order_id='o1',current_amount='1000.00',has_discount=False)
                del body[field]; self.stub.body = body; self.assert_bad()

    def test_C4_invalid_types_values_and_identity(self):
        cases = [('order_id','other'),('order_id',1),('current_amount',1000),
            ('current_amount','-1.00'),('current_amount','NaN'),('current_amount','Infinity'),
            ('current_amount','1.001'),('current_amount',None),('current_amount','1e3'),
            ('current_amount','1000000000000.00'),('has_discount','false'),('has_discount',0)]
        for field,value in cases:
            with self.subTest(field=field,value=value):
                self.stub.body = dict(order_id='o1',current_amount='1000.00',has_discount=False)
                self.stub.body[field] = value; self.assert_bad()

    def test_C5_invalid_json_and_content_type(self):
        for raw in [b'{', b'[]', b'null', b'\xff']:
            with self.subTest(raw=raw): self.stub.raw = raw; self.assert_bad()
        self.stub.raw = None; self.stub.content_type = 'text/html'; self.assert_bad()

    def test_C6_provider_errors(self):
        for status,code,expected in [(404,'ORDER_NOT_FOUND',404),(500,'PRICING_UNAVAILABLE',502),
                                      (429,'PRICING_UNAVAILABLE',502)]:
            with self.subTest(status=status):
                self.stub.status = status; self.assert_bad(code,expected)

    def test_C7_timeout(self):
        self.stub.delay = 0.3
        self.assert_bad('PRICING_TIMEOUT',504)


    def test_C8_content_length_must_match_body(self):
        import json
        self.stub.raw = json.dumps(self.stub.body).encode()
        self.stub.content_length = len(self.stub.raw)
        self.assertEqual(self.adapter.get('o1', 'u1').amount, Decimal('1000.00'))
        self.stub.content_length += 1
        self.assert_bad()

    def test_C9_incomplete_chunked_response(self):
        self.stub.chunked = True
        self.stub.raw = b'20\r\nshort'
        self.assert_bad()

    def test_C10_oversized_response(self):
        from promo.http import MAX_BODY
        self.stub.body['extra'] = 'x' * MAX_BODY
        self.assert_bad()

    def test_C11_redirect_is_followed_and_contract_still_enforced(self):
        with running_server(PricingStub().handler()) as target_url:
            self.stub.status = 302
            self.stub.location = target_url + '/orders/o1/pricing?user_id=u1'
            value = self.adapter.get('o1', 'u1')
            self.assertEqual((value.order_id, value.amount, value.has_discount),
                             ('o1', Decimal('1000'), False))
        bad = PricingStub(); bad.content_type = 'text/html'
        with running_server(bad.handler()) as bad_url:
            self.stub.location = bad_url + '/orders/o1/pricing'
            self.assert_bad()
