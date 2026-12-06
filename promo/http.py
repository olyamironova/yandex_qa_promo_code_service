"""HTTP boundary for the public API and the external Pricing Service."""
from decimal import Decimal
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler
import json
import re
import socket
import sqlite3
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from promo.core import Error, Pricing, Service, valid_money

MAX_BODY = 65536

class PricingAdapter:
    def __init__(self, base_url: str, timeout: float = 2):
        self.base_url, self.timeout = base_url.rstrip('/'), timeout

    def get(self, order_id: str, user_id: str) -> Pricing:
        url = f'{self.base_url}/orders/{quote(order_id, safe="")}/pricing?{urlencode({"user_id":user_id})}'
        request = Request(url, headers={'Accept':'application/json'})
        try:
            with urlopen(request, timeout=self.timeout) as response:
                if response.status != 200 or response.headers.get_content_type() != 'application/json':
                    raise Error('PRICING_BAD_RESPONSE',502)
                length_header = response.headers.get('Content-Length')
                try:
                    expected_length = None if length_header is None else int(length_header)
                except ValueError as exc:
                    raise Error('PRICING_BAD_RESPONSE', 502) from exc
                if expected_length is not None and not 0 <= expected_length <= MAX_BODY:
                    raise Error('PRICING_BAD_RESPONSE', 502)
                raw = response.read(MAX_BODY+1)
                if len(raw) > MAX_BODY or (expected_length is not None and len(raw) != expected_length):
                    raise Error('PRICING_BAD_RESPONSE',502)
        except HTTPError as exc:
            exc.close()
            if exc.code == 404:
                raise Error('ORDER_NOT_FOUND',404) from exc
            raise Error('PRICING_UNAVAILABLE',502) from exc
        except HTTPException as exc:
            raise Error('PRICING_BAD_RESPONSE', 502) from exc
        except (TimeoutError, socket.timeout) as exc:
            raise Error('PRICING_TIMEOUT',504) from exc
        except URLError as exc:
            if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                raise Error('PRICING_TIMEOUT',504) from exc
            raise Error('PRICING_UNAVAILABLE',502) from exc
        except (OSError, ValueError) as exc:
            raise Error('PRICING_UNAVAILABLE',502) from exc
        return parse_pricing_response(raw, order_id)


def parse_pricing_response(raw: bytes, order_id: str) -> Pricing:
    """Validate the consumer contract independently of HTTP transport."""
    try:
        value = json.loads(raw)
        if not isinstance(value,dict) or not isinstance(value['order_id'],str) or value['order_id'] != order_id:
            raise ValueError('Wrong order')
        amount = value['current_amount']
        if not isinstance(amount,str) or not re.fullmatch(r'[0-9]{1,12}(?:\.[0-9]{1,2})?',amount):
            raise ValueError('Invalid decimal string')
        amount = Decimal(amount)
        if not valid_money(amount) or type(value['has_discount']) is not bool:
            raise ValueError('Invalid values')
        return Pricing(order_id,amount,value['has_discount'])
    except (ValueError, KeyError, TypeError, UnicodeError) as exc:
        raise Error('PRICING_BAD_RESPONSE',502) from exc


def api_handler(service: Service) -> type[BaseHTTPRequestHandler]:
    """Create a handler bound to a service, without starting a server."""
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status: int, value: dict) -> None:
            body = json.dumps(value).encode()
            self.send_response(status)
            self.send_header('Content-Type','application/json; charset=utf-8')
            self.send_header('Content-Length',str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if self.path != '/promo/apply':
                self.reply(404,{'error':'NOT_FOUND'}); return
            try:
                try:
                    if self.headers.get_content_type() != 'application/json':
                        raise ValueError('Expected JSON')
                    length = int(self.headers.get('Content-Length','0'))
                    if not 0 < length <= MAX_BODY:
                        raise ValueError('Invalid body length')
                    value = json.loads(self.rfile.read(length))
                    if not isinstance(value,dict) or set(value) != {'code','user_id','order_id'}:
                        raise ValueError('Invalid fields')
                except (ValueError, UnicodeError) as exc:
                    raise Error('INVALID_REQUEST',400) from exc
                result = service.apply(value['code'],value['user_id'],value['order_id'])
                self.reply(200,result)
            except Error as exc:
                self.reply(exc.status,{'error':exc.code})
            except sqlite3.Error:
                self.reply(500,{'error':'STORAGE_ERROR'})

        def log_message(self, *_): pass
    return Handler
