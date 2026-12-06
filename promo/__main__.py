"""Run the educational promo API: python -m promo --help."""
import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from http.server import ThreadingHTTPServer
import json
from promo.core import Promo, Store, Service, Error
from promo.http import PricingAdapter, api_handler


def main() -> None:
    parser = argparse.ArgumentParser(description='Promo application API')
    parser.add_argument('--db', default='promo.sqlite')
    parser.add_argument('--pricing-url', default='http://127.0.0.1:8001')
    parser.add_argument('--port', type=int, default=8080)
    parser.add_argument('--seed-demo', action='store_true', help='Add SAVE10 if absent')
    args = parser.parse_args()
    store = Store(args.db)
    if args.seed_demo:
        try: store.get('SAVE10')
        except Error:
            now = datetime.now(timezone.utc)
            store.add(Promo('SAVE10','PERCENT',Decimal('10'),now-timedelta(days=1),
                            now+timedelta(days=30),Decimal('1000')))
    service = Service(store,PricingAdapter(args.pricing_url),lambda:datetime.now(timezone.utc))
    server = ThreadingHTTPServer(('127.0.0.1',args.port),api_handler(service))
    print(json.dumps({'listening':f'http://127.0.0.1:{server.server_port}'}),flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close(); store.close()

if __name__ == '__main__': main()
