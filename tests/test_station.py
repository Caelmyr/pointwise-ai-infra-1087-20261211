from contextlib import redirect_stdout
from http.client import HTTPConnection
from io import BytesIO, StringIO
import json
from threading import Thread
import unittest
from unittest.mock import patch

from rolltally.__main__ import main
from rolltally.station import bench, demo, fuzz, run, server
from rolltally.station.http import RequestProblem, content, exchange, read_json
from tests.yard import accounts, card_body, evidence, incoming, ordinary, settlement


class TestStation(unittest.TestCase):
    def setUp(self):
        self.ledger = accounts(self)

    def test_bench_handles_non_divisible_tail_with_all_sample_weight(self):
        measurements = bench(self.ledger, 49, 2)
        self.assertEqual((49, 2, 196), (measurements['records'], measurements['packets'], measurements['used_weight']))
        self.assertGreaterEqual(measurements['p95_ms'], measurements['median_ms'])
        self.assertGreater(measurements['peak_bytes'], 0)
        with self.assertRaisesRegex(ValueError, 'benchmark rows'):
            bench(self.ledger, 4513, 2)

    def test_demo_releases_paper_and_accounts_verifies_real_receipt(self):
        toured = demo(self.ledger)
        self.assertEqual('active', toured['activation']['state'])
        self.assertEqual(5, toured['floor']['released_units'])
        self.assertEqual(12840, toured['receipt']['payout'])
        self.assertEqual(12840, toured['verified']['payout'])
        self.assertEqual(toured, demo(self.ledger))

    def test_deterministic_fuzz_replays_and_rejects_each_tampered_identity(self):
        one = fuzz(self.ledger, 7, 1581)
        two = fuzz(self.ledger, 7, 1581)
        self.assertEqual(one, two)
        self.assertEqual({'rounds': 7, 'seed': 1581, 'same_receipts': 7, 'conflicts_found': 7}, one)

    def test_command_line_reads_json_from_stdin_and_writes_same_report(self):
        payload = ordinary()
        output = StringIO()
        with patch('sys.stdin', StringIO(json.dumps(payload))), redirect_stdout(output):
            main(['--db', str(self.ledger.filename), 'audit'])
        self.assertEqual(run(self.ledger, 'audit', payload), json.loads(output.getvalue()))
        self.assertFalse(self.ledger.filename.exists())

    def test_http_payload_rejects_truncated_utf8_and_duplicate_nested_key(self):
        cases = [(b'{"rates":[]}', 99), (b'\xff', 1), (b'{"x":{"y":1,"y":2}}', 19)]
        for body, count in cases:
            headers = {'Content-Type': 'application/json', 'Content-Length': str(count)}
            with self.subTest(body=body), self.assertRaises(RequestProblem) as violation:
                content(headers, BytesIO(body))
            self.assertEqual(400, violation.exception.status)
        with self.assertRaisesRegex(ValueError, 'JSON field repeats'):
            read_json('{"packing": true, "packing": false}')

    def test_wrong_content_types_and_lengths_fail_before_reading(self):
        fitting = {'Content-Type': 'application/json'}
        candidates = [({'Content-Type': 'text/plain'}, 415), (dict(fitting, **{'Content-Length': '-8'}), 411),
                      (dict(fitting, **{'Content-Length': '4000001'}), 413),
                      (dict(fitting, **{'Transfer-Encoding': 'chunked'}), 400)]
        for headers, code in candidates:
            data = BytesIO(b'{"year":1}')
            with self.subTest(status=code), self.assertRaises(RequestProblem) as raised:
                content(headers, data)
            self.assertEqual(code, raised.exception.status)
            self.assertEqual(0, data.tell())

    def test_method_and_unknown_operation_do_not_consume_payload(self):
        def unused():
            raise AssertionError('unauthorized method attempted to read payload')

        self.assertEqual(404, exchange(self.ledger, 'GET', '/desk/does-not-exist', unused)[0])
        self.assertEqual(405, exchange(self.ledger, 'GET', '/desk/settle', unused)[0])
        self.assertEqual(200, exchange(self.ledger, 'GET', '/healthz', unused)[0])
        self.assertIn('/desk/settle', exchange(self.ledger, 'GET', '/routes', unused)[1]['post'])

    def test_real_http_activates_card_sends_boxes_and_reads_accounts(self):
        with server('127.0.0.1', 0, self.ledger) as worker:
            loop = Thread(target=worker.serve_forever, kwargs={'poll_interval': .01})
            loop.start()
            try:
                def post(action, data):
                    conn = HTTPConnection(*worker.server_address, timeout=2)
                    try:
                        conn.request('POST', '/desk/' + action, json.dumps(data), {'Content-Type': 'application/json'})
                        reply = conn.getresponse()
                        return reply.status, json.loads(reply.read())
                    finally:
                        conn.close()

                status, audited = post('audit', ordinary())
                self.assertEqual(200, status)
                self.assertEqual('active', post('activate', card_body(audited))[1]['state'])
                self.assertEqual(200, post('arrival', incoming())[0])
                self.assertEqual(404, post('receipt', {'order': 'freight-3', 'slip': 'first-slip'})[0])
                self.assertEqual(422, post('settle', settlement('known-1'))[0])
                self.assertEqual(200, post('inspect', evidence())[0])
                status, committed = post('settle', settlement('known-1'))
                self.assertEqual((200, 5930), (status, committed['payout']))
                self.assertEqual((200, committed), post('receipt', {'order': 'freight-3', 'slip': 'first-slip'}))
                self.assertEqual(409, post('inspect', evidence(grade=2))[0])
            finally:
                worker.shutdown()
                loop.join(timeout=2)

    def test_framing_allows_valid_utf8_and_charset_parameter(self):
        body = '{"label":"纸卷"}'.encode('utf-8')
        headers = {'Content-Type': 'application/json; charset=UTF-8', 'Content-Length': str(len(body))}
        self.assertEqual({'label': '纸卷'}, content(headers, BytesIO(body)))
        premature = dict(headers, **{'Content-Length': str(len(body) - 2)})
        with self.assertRaises(RequestProblem) as invalid:
            content(premature, BytesIO(body))
        self.assertEqual(400, invalid.exception.status)
