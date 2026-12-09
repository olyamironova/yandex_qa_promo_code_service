"""Controlled HTTP provider; does not implement a real shop."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time

@contextmanager
def running_server(handler):
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval':0.01}, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}'
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=2)

class PricingStub:
    def __init__(self):
        self.body = dict(order_id='o1', current_amount='1000.00', has_discount=False)
        self.status, self.delay, self.raw, self.content_type = 200, 0, None, 'application/json'
        self.calls = []
        self.content_length = None
        self.chunked = False
        self.location = None

    def handler(self):
        state = self
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                state.calls.append((self.command, self.path, self.headers.get('Accept')))
                time.sleep(state.delay)
                self.send_response(state.status)
                self.send_header('Content-Type',state.content_type)
                if state.content_length is not None:
                    self.send_header('Content-Length', str(state.content_length))
                if state.chunked:
                    self.send_header('Transfer-Encoding', 'chunked')
                if state.location is not None:
                    self.send_header('Location', state.location)
                self.end_headers()
                try:
                    self.wfile.write(state.raw if state.raw is not None else json.dumps(state.body).encode())
                except (BrokenPipeError, ConnectionResetError): pass
            def log_message(self, *_): pass
        return Handler
