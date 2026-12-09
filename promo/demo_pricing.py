"""Local Pricing stub for manual demo only, never a real pricing engine."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import urlparse, parse_qs

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlparse(self.path)
        status = 200 if url.path == '/orders/o1/pricing' and parse_qs(url.query).get('user_id') else 404
        value = dict(order_id='o1',current_amount='1000.00',has_discount=False) if status == 200 else {'error':'ORDER_NOT_FOUND'}
        body = json.dumps(value).encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def log_message(self, *_): pass

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Local demo Pricing stub')
    parser.add_argument('--port',type=int,default=8001)
    args = parser.parse_args()
    server = ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    print(json.dumps({'listening':f'http://127.0.0.1:{server.server_port}'}),flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()
