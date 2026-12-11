"""Expose the operations terminal over HTTP using the same request contracts."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import urlsplit

from ..archives import Clash, Missing
from ..ratings import encode
from .actions import COMMANDS, run


class RequestProblem(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'JSON field repeats: {key}')
        result[key] = value
    return result


def read_json(raw):
    return json.loads(raw, object_pairs_hook=unique_object)


def content(headers, stream):
    mime = headers.get('Content-Type', '').partition(';')[0].strip().lower()
    if mime != 'application/json':
        raise RequestProblem(415, 'send application/json')
    if headers.get('Transfer-Encoding'):
        raise RequestProblem(400, 'framed transfer encoding is unsupported')
    count = headers.get('Content-Length', '')
    if not count.isascii() or not count.isdecimal() or len(count) > 10:
        raise RequestProblem(411, 'content length required')
    nbytes = int(count)
    if nbytes > 4_000_000:
        raise RequestProblem(413, 'body exceeds dock terminal storage')
    raw = stream.read(nbytes)
    if len(raw) != nbytes:
        raise RequestProblem(400, 'truncated request body')
    try:
        return read_json(raw.decode('utf-8'))
    except (ValueError, UnicodeError) as failure:
        raise RequestProblem(400, str(failure)) from failure


def exchange(ledger, method, path, body):
    route = urlsplit(path).path
    if method == 'GET' and route == '/healthz':
        return 200, {'state': 'ready', 'service': 'rolltally'}
    if method == 'GET' and route == '/routes':
        return 200, {'get': ['/healthz', '/routes'], 'post': [f'/desk/{command}' for command in COMMANDS]}
    if not route.startswith('/desk/') or route[6:] not in COMMANDS:
        return 404, {'error': 'unknown terminal operation'}
    if method != 'POST':
        return 405, {'error': 'submit operation with POST'}
    try:
        return 200, run(ledger, route[6:], body())
    except RequestProblem as failure:
        return failure.status, {'error': str(failure)}
    except Missing as failure:
        return 404, {'error': str(failure)}
    except Clash as failure:
        return 409, {'error': str(failure)}
    except (ValueError, TypeError, KeyError) as failure:
        return 422, {'error': str(failure)}


def server(host, port, ledger):
    class DeskHandler(BaseHTTPRequestHandler):
        def respond(self):
            status, reply = exchange(ledger, self.command, self.path, lambda: content(self.headers, self.rfile))
            encoded = encode(reply).encode('ascii')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        do_GET = respond
        do_POST = respond

        def log_message(self, format_text, *args):
            pass

    return ThreadingHTTPServer((host, port), DeskHandler)
