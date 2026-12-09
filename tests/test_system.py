import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from tempfile import TemporaryDirectory
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from promo.core import Store, Service
from promo.http import PricingAdapter, api_handler
from tests.helpers import NOW, promo
from tests.http_stub import PricingStub, running_server

class SystemTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path = self.tmp.name+'/test.sqlite'
        self.store = Store(self.path); self.addCleanup(self.store.close)
        self.stub = PricingStub()
        self.pricing_ctx = running_server(self.stub.handler())
        url = self.pricing_ctx.__enter__(); self.addCleanup(self.pricing_ctx.__exit__,None,None,None)
        self.service = Service(self.store,PricingAdapter(url,timeout=0.1),lambda:NOW)
        self.api_ctx = running_server(api_handler(self.service))
        self.url = self.api_ctx.__enter__(); self.addCleanup(self.api_ctx.__exit__,None,None,None)

    def post(self,user='u1',raw=None):
        body = raw if raw is not None else json.dumps(dict(code='SAVE10',user_id=user,order_id='o1')).encode()
        request = Request(self.url+'/promo/apply',body,{'Content-Type':'application/json'})
        try: response = urlopen(request,timeout=5)
        except HTTPError as e: response = e
        with response: return response.status,json.load(response)

    def test_S1_success_and_persistence(self):
        self.store.add(promo())
        self.assertEqual(self.post(),(200,dict(original_amount='1000.00',discount='100.00',final_amount='900.00')))
        second = Store(self.path)
        try: self.assertEqual(second.stats('SAVE10'),(1,1))
        finally: second.close()
        self.assertEqual(self.stub.calls[0][1],'/orders/o1/pricing?user_id=u1')

    def test_S2_repeat_and_new_user(self):
        self.store.add(promo(once_per_user=True))
        self.assertEqual(self.post()[0],200)
        self.assertEqual(self.post(),(409,{'error':'ALREADY_USED'}))
        self.assertEqual(self.store.stats('SAVE10'),(1,1))
        self.assertEqual(self.post('u2')[0],200)
        self.assertEqual(self.store.stats('SAVE10'),(2,2))

    def test_S3_parallel_last_use_across_connections(self):
        self.store.add(promo(usage_limit=1))
        other = Store(self.path)
        self.addCleanup(other.close)
        second_service = Service(other,self.service.pricing,lambda:NOW)
        with running_server(api_handler(second_service)) as second_url:
            first_url = self.url
            def send(url):
                req = Request(url+'/promo/apply',json.dumps(dict(code='SAVE10',user_id='u1',order_id='o1')).encode(),{'Content-Type':'application/json'})
                try: response = urlopen(req,timeout=5)
                except HTTPError as e: response = e
                with response: return response.status,json.load(response)
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(send,[first_url,second_url]))
        self.assertEqual(sorted(status for status,_ in results),[200,409])
        self.assertIn((409,{'error':'LIMIT_EXHAUSTED'}),results)
        self.assertEqual(self.store.stats('SAVE10'),(1,1))

    def test_S4_provider_failure_then_recovery(self):
        self.store.add(promo())
        self.stub.status = 500
        self.assertEqual(self.post(),(502,{'error':'PRICING_UNAVAILABLE'}))
        self.assertEqual(self.store.stats('SAVE10'),(0,0))
        self.stub.status = 200
        self.assertEqual(self.post()[0],200)
        self.assertEqual(self.store.stats('SAVE10'),(1,1))

    def test_S5_business_failures_no_mutation(self):
        self.store.add(promo(incompatible=True))
        for scenario,code in [('discount','INCOMPATIBLE_DISCOUNT'),('amount','BELOW_MINIMUM'),('time','OUTSIDE_PERIOD')]:
            with self.subTest(scenario=scenario):
                self.stub.body['has_discount'] = scenario == 'discount'
                self.stub.body['current_amount'] = '999.99' if scenario == 'amount' else '1000.00'
                self.service.clock = lambda: NOW+timedelta(days=1) if scenario == 'time' else NOW
                self.assertEqual(self.post(),(409,{'error':code}))
                self.assertEqual(self.store.stats('SAVE10'),(0,0))

    def test_S6_fixed_discount_above_total(self):
        self.store.add(promo(kind='FIXED',value=Decimal('1500')))
        self.assertEqual(self.post(),(200,dict(original_amount='1000.00',discount='1000.00',final_amount='0.00')))
        self.assertEqual(self.store.stats('SAVE10'),(1,1))

    def test_S7_invalid_public_request(self):
        self.store.add(promo())
        for body in [b'{',b'[]',b'{}',b'{"code":"SAVE10","user_id":true,"order_id":"o1"}']:
            with self.subTest(body=body):
                self.assertEqual(self.post(raw=body),(400,{'error':'INVALID_REQUEST'}))
                self.assertEqual(self.store.stats('SAVE10'),(0,0))
        self.assertEqual(self.stub.calls,[])

    def test_S8_timeout_and_bad_contract_no_mutation(self):
        self.store.add(promo())
        self.stub.body['current_amount'] = 'NaN'
        self.assertEqual(self.post(),(502,{'error':'PRICING_BAD_RESPONSE'}))
        self.assertEqual(self.store.stats('SAVE10'),(0,0))
        self.stub.body['current_amount'] = '1000.00'; self.stub.delay = 0.3
        self.assertEqual(self.post(),(504,{'error':'PRICING_TIMEOUT'}))
        self.assertEqual(self.store.stats('SAVE10'),(0,0))

    def test_S9_cli_process_smoke(self):
        import subprocess
        import sys
        demo = subprocess.Popen([sys.executable,'-m','promo.demo_pricing','--port','0'],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        def stop_demo():
            demo.terminate()
            try: demo.communicate(timeout=3)
            except subprocess.TimeoutExpired: demo.kill(); demo.communicate()
        self.addCleanup(stop_demo)
        demo_url = json.loads(demo.stdout.readline())['listening']
        process = subprocess.Popen([sys.executable,'-m','promo','--db',self.tmp.name+'/cli.sqlite',
            '--pricing-url',demo_url,'--port','0','--seed-demo'],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        def stop():
            process.terminate()
            try: process.communicate(timeout=3)
            except subprocess.TimeoutExpired: process.kill(); process.communicate()
        self.addCleanup(stop)
        self.url = json.loads(process.stdout.readline())['listening']
        self.assertEqual(self.post(),(200,dict(original_amount='1000.00',discount='100.00',final_amount='900.00')))
        saved = Store(self.tmp.name+'/cli.sqlite')
        try: self.assertEqual(saved.stats('SAVE10'),(1,1))
        finally: saved.close()


    def test_S10_incomplete_response_then_recovery(self):
        self.store.add(promo())
        self.stub.raw = json.dumps(self.stub.body).encode()
        self.stub.content_length = len(self.stub.raw) + 1
        self.assertEqual(self.post(), (502, {'error': 'PRICING_BAD_RESPONSE'}))
        self.assertEqual(self.store.stats('SAVE10'), (0, 0))
        self.stub.content_length = len(self.stub.raw)
        self.assertEqual(self.post()[0], 200)
        self.assertEqual(self.store.stats('SAVE10'), (1, 1))

    def test_S11_incomplete_chunked_response_no_mutation(self):
        self.store.add(promo())
        self.stub.chunked = True
        self.stub.raw = b'20\r\nshort'
        self.assertEqual(self.post(), (502, {'error': 'PRICING_BAD_RESPONSE'}))
        self.assertEqual(self.store.stats('SAVE10'), (0, 0))

    def test_S12_unknown_api_path(self):
        self.store.add(promo())
        request = Request(self.url+'/promo/unknown', json.dumps(dict(code='SAVE10',user_id='u1',order_id='o1')).encode(),
                          {'Content-Type':'application/json'})
        try: response = urlopen(request,timeout=5)
        except HTTPError as e: response = e
        with response: self.assertEqual(response.status,404)
        self.assertEqual(self.store.stats('SAVE10'),(0,0))
        self.assertEqual(self.stub.calls,[])

    def test_S13_parallel_once_per_user_across_connections(self):
        self.store.add(promo(once_per_user=True))
        other = Store(self.path)
        self.addCleanup(other.close)
        second_service = Service(other,self.service.pricing,lambda:NOW)
        with running_server(api_handler(second_service)) as second_url:
            first_url = self.url
            def send(url):
                req = Request(url+'/promo/apply',json.dumps(dict(code='SAVE10',user_id='u1',order_id='o1')).encode(),{'Content-Type':'application/json'})
                try: response = urlopen(req,timeout=5)
                except HTTPError as e: response = e
                with response: return response.status,json.load(response)
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(send,[first_url,second_url]))
        self.assertEqual(sorted(status for status,_ in results),[200,409])
        self.assertIn((409,{'error':'ALREADY_USED'}),results)
        self.assertEqual(self.store.stats('SAVE10'),(1,1))
