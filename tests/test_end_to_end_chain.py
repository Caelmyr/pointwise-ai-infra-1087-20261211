"""End-to-end regression for calibration invariance and the dispatch chain.

Covers the incident in the task: the same weighted blind audit scored
differently after uneven slicing (one shape blocked, another issued a card),
and an already released roll could reappear on a later settlement.
"""
import json
import unittest
from http.client import HTTPConnection
from threading import Thread

from rolltally.archives import Ledger, Missing
from rolltally.payments import statement_totals
from rolltally.station import COMMANDS, run, server
from tests.yard import (accounts, archived_duplicate, card_body, evidence, incoming,
                        ordinary, ready, settlement)


def exact_three_quarter_audit(revision='chain-34', shape='whole'):
    """Nine-cell weighted matrix [[3,0,0],[0,2,0],[0,4,3]] -> kappa 3/4."""
    core = [
        {'uid': 'p00', 'station': 'north', 'revision': revision, 'day': 22, 'weight': 3,
         'reference': 0, 'predicted': 0, 'state': 'blind'},
        {'uid': 'p11', 'station': 'north', 'revision': revision, 'day': 23, 'weight': 2,
         'reference': 1, 'predicted': 1, 'state': 'blind'},
        {'uid': 'p21', 'station': 'south', 'revision': revision, 'day': 24, 'weight': 4,
         'reference': 2, 'predicted': 1, 'state': 'blind'},
        {'uid': 'p22', 'station': 'south', 'revision': revision, 'day': 25, 'weight': 3,
         'reference': 2, 'predicted': 2, 'state': 'blind'},
    ]
    junk = [
        {'uid': 'pad', 'station': 'south', 'revision': revision, 'day': 22, 'weight': 0,
         'reference': None, 'predicted': None, 'state': 'padding'},
        {'uid': 'train', 'station': 'north', 'revision': revision, 'day': 22, 'weight': 900,
         'reference': 2, 'predicted': 0, 'state': 'practice'},
        {'uid': 'before', 'station': 'north', 'revision': revision, 'day': 19, 'weight': 200,
         'reference': 2, 'predicted': 0, 'state': 'blind'},
        {'uid': 'after', 'station': 'south', 'revision': revision, 'day': 29, 'weight': 200,
         'reference': 2, 'predicted': 0, 'state': 'blind'},
        {'uid': 'rev-old', 'station': 'north', 'revision': 'other', 'day': 22, 'weight': 200,
         'reference': 0, 'predicted': 2, 'state': 'blind'},
    ]
    base = {'revision': revision, 'start': 20, 'end': 28}
    if shape == 'whole':
        packets = [{'key': 'whole', 'rows': core + junk}]
    elif shape == 'split':
        packets = [{'key': 'a', 'rows': [core[0], junk[0]]},
                   {'key': 'b', 'rows': [core[1], core[2], junk[1]]},
                   {'key': 'c', 'rows': [core[3], *junk[2:]]}]
    elif shape == 'reshuffled':
        packets = [{'key': 'c', 'rows': [core[3], junk[3], junk[4], junk[2]]},
                   {'key': 'a', 'rows': [core[0], junk[0], core[0]]},
                   {'key': 'b', 'rows': [junk[1], core[2], core[1]]}]
    else:
        raise ValueError(shape)
    return dict(base, packets=packets)


class TestCalibrationChain(unittest.TestCase):
    def test_global_matrix_score_is_invariant_to_packaging(self):
        reports = {shape: run(accounts(self), 'audit', exact_three_quarter_audit(shape=shape))
                   for shape in ('whole', 'split', 'reshuffled')}
        for shape, report in reports.items():
            self.assertEqual('3/4', report['kappa'], shape)
            self.assertEqual(12, report['weight'], shape)
            self.assertEqual([[3, 0, 0], [0, 2, 0], [0, 4, 3]], report['cells'], shape)
            self.assertEqual((4, 192), (report['observed_distance'], report['expected_distance']))
        self.assertEqual(reports['whole']['stamp'], reports['split']['stamp'])
        self.assertEqual(reports['whole']['stamp'], reports['reshuffled']['stamp'])

    def test_whole_and_split_activations_seal_the_same_card_in_one_ledger(self):
        ledger = accounts(self)
        whole = run(ledger, 'audit', exact_three_quarter_audit(shape='whole'))
        first = run(ledger, 'activate', card_body(whole, fee=260, rates=(4200, 3100, 1900)))
        split = run(ledger, 'audit', exact_three_quarter_audit(shape='split'))
        second = run(ledger, 'activate', card_body(split, fee=260, rates=(4200, 3100, 1900)))
        self.assertEqual('active', first['state'])
        self.assertEqual(first['card'], second['card'])
        self.assertEqual('3/4', first['card']['kappa'])

    def test_exact_floor_passes_and_zero_expected_keeps_support_but_blocks(self):
        ledger = accounts(self)
        at_floor = run(ledger, 'audit', exact_three_quarter_audit())
        self.assertEqual('active', run(ledger, 'activate', card_body(at_floor))['state'])

        constant = {'revision': 'constant', 'start': 1, 'end': 9,
                    'packets': [{'key': 'one', 'rows': [
                        {'uid': 'c1', 'station': 's', 'revision': 'constant', 'day': 2, 'weight': 3,
                         'reference': 2, 'predicted': 2, 'state': 'blind'},
                        {'uid': 'c2', 'station': 's', 'revision': 'constant', 'day': 3, 'weight': 7,
                         'reference': 2, 'predicted': 2, 'state': 'blind'}]}]}
        view = run(ledger, 'audit', constant)
        self.assertIsNone(view['kappa'])
        self.assertEqual(0, view['expected_distance'])
        self.assertEqual(10, view['weight'])
        blocked = run(ledger, 'activate', card_body(view, fee=1))
        self.assertEqual('blocked', blocked['state'])
        with self.assertRaises(Missing):
            run(ledger, 'card', {'revision': 'constant'})

    def test_ordinary_audit_split_would_have_blocked_under_per_file_average(self):
        # The yard ordinary batch is the incident dataset: width-1 slices used
        # to average to kappa 0; the global matrix keeps 10/11 everywhere.
        body = ordinary()
        rows = body['packets'][0]['rows']
        split = {'revision': body['revision'], 'start': body['start'], 'end': body['end'],
                 'packets': [{'key': f'f{i}', 'rows': rows[i:i + 1]}
                             for i in range(len(rows))]}
        self.assertEqual('10/11', run(accounts(self), 'audit', split)['kappa'])


class TestDispatchStrategy(unittest.TestCase):
    def setUp(self):
        self.ledger = accounts(self)
        self.card = ready(self.ledger)  # card yard-2, order freight-3, known-1 inspected

    def test_partial_dispatch_then_supplement_with_fees_and_retry(self):
        note = incoming()  # known-1 mass 2, late-2 mass 3
        first_body = dict(note, slip='wave-1', checks=[evidence()])
        first = run(self.ledger, 'dispatch', first_body)
        self.assertEqual('signed', first['state'])
        self.assertEqual(['known-1'], first['selected'])
        self.assertEqual(['late-2'], first['waiting'])
        self.assertEqual((6020, 90, 5930),
                         (first['receipt']['gross'], first['receipt']['fee'], first['receipt']['payout']))

        retry = run(self.ledger, 'dispatch', first_body)
        self.assertEqual('confirmed', retry['state'])
        self.assertTrue(retry['retry'])
        self.assertEqual(first['receipt']['fingerprint'], retry['receipt']['fingerprint'])

        run(self.ledger, 'inspect', evidence('late-2', grade=2))
        second = run(self.ledger, 'dispatch',
                     dict(note, slip='wave-2', checks=[evidence(), evidence('late-2', grade=2)]))
        self.assertEqual('signed', second['state'])
        self.assertEqual(['late-2'], second['selected'])
        self.assertEqual((5175, 90, 5085),
                         (second['receipt']['gross'], second['receipt']['fee'], second['receipt']['payout']))
        self.assertEqual(self.card['fingerprint'], second['receipt']['card'])

        totals = run(self.ledger, 'totals', {'order': 'freight-3'})
        self.assertEqual(2, len(totals['statements']))
        self.assertEqual((11015, 180), (totals['paid'], totals['fees']))
        floor = run(self.ledger, 'floor', {'order': 'freight-3'})
        by_roll = {row['roll']: row for row in floor['rolls']}
        self.assertEqual('released', by_roll['known-1']['state'])
        self.assertEqual(['wave-1'], by_roll['known-1']['slips'])
        self.assertEqual('released', by_roll['late-2']['state'])
        self.assertEqual(['wave-2'], by_roll['late-2']['slips'])
        self.assertEqual((5, 0), (floor['released_units'], floor['waiting_units']))

        # Restart reopens the same SQLite state.
        reopened = Ledger(self.ledger.filename)
        self.assertEqual(5930, run(reopened, 'receipt',
                                  {'order': 'freight-3', 'slip': 'wave-1'})['payout'])
        self.assertEqual(5085, run(reopened, 'receipt',
                                  {'order': 'freight-3', 'slip': 'wave-2'})['payout'])
        self.assertEqual(11015, run(reopened, 'totals', {'order': 'freight-3'})['paid'])

    def test_historic_voucher_then_new_supplement_never_rehands_roll(self):
        old = archived_duplicate(self.ledger, self.card, 'old-cashbook-page')
        run(self.ledger, 'inspect', evidence('late-2', grade=2))
        body = dict(incoming(), slip='supplement-2',
                    checks=[evidence(), evidence('late-2', grade=2)])
        signed = run(self.ledger, 'dispatch', body)
        self.assertEqual(['late-2'], signed['selected'])
        self.assertEqual(['known-1'], signed['already_settled'])
        new = signed['receipt']
        self.assertEqual((6020, 90, 5930), (old['gross'], old['fee'], old['payout']))
        self.assertEqual((5175, 90, 5085), (new['gross'], new['fee'], new['payout']))

        again = run(self.ledger, 'dispatch', body)
        self.assertEqual('confirmed', again['state'])
        self.assertEqual(new['fingerprint'], again['receipt']['fingerprint'])

        # A further whole-note re-upload under yet another supplement number waits.
        extra = run(self.ledger, 'dispatch', dict(incoming(), slip='again-number',
                                                  checks=[evidence(), evidence('late-2', grade=2)]))
        self.assertEqual('waiting', extra['state'])
        self.assertEqual([], extra['selected'])
        with self.assertRaises(Missing):
            run(self.ledger, 'receipt', {'order': 'freight-3', 'slip': 'again-number'})

        records = run(self.ledger, 'receipts', {'order': 'freight-3'})['records']
        self.assertEqual(['old-cashbook-page', 'supplement-2'], [r['slip'] for r in records])
        self.assertEqual([], statement_totals([old, new])['duplicate_rolls'])
        floor = {row['roll']: row for row in run(self.ledger, 'floor', {'order': 'freight-3'})['rolls']}
        self.assertEqual(['old-cashbook-page'], floor['known-1']['slips'])
        self.assertEqual(['supplement-2'], floor['late-2']['slips'])

    def test_dispatch_without_new_evidence_waits_instead_of_signing_empty_slip(self):
        # ready() already filed known-1's check but no payout exists yet, so the
        # first request signs the one currently eligible roll.
        result = run(self.ledger, 'dispatch', dict(incoming(), slip='early-request'))
        self.assertEqual('signed', result['state'])
        self.assertEqual(['known-1'], result['selected'])
        waiting = run(self.ledger, 'dispatch', dict(incoming(), slip='nothing-new'))
        self.assertEqual('waiting', waiting['state'])
        self.assertEqual(['late-2'], waiting['waiting'])
        with self.assertRaises(Missing):
            run(self.ledger, 'receipt', {'order': 'freight-3', 'slip': 'nothing-new'})

    def test_failed_signing_rolls_back_everything_in_the_dispatch_transaction(self):
        # A card whose single fee exceeds any roll gross makes payout fail; the
        # order/evidence writes in the same request must roll back too.
        ledger = accounts(self)
        audit = run(ledger, 'audit', ordinary())
        run(ledger, 'activate', card_body(audit, fee=100000, rates=(100, 100, 100)))
        body = {'order': 'doomed-order', 'revision': 'yard-2',
                'rolls': [{'roll': 'tiny', 'mass': 1}], 'slip': 'doomed-slip',
                'checks': [{'order': 'doomed-order', 'roll': 'tiny', 'revision': 'yard-2',
                            'independent': 'ref-tiny', 'grade': 0, 'day': 1}]}
        with self.assertRaisesRegex(ValueError, 'handling fee'):
            run(ledger, 'dispatch', body)
        with ledger.open() as journal:
            with self.assertRaises(Missing):
                journal.read('order', '', 'doomed-order')
            self.assertIsNone(journal.find('payout', 'doomed-order', 'doomed-slip'))
            self.assertIsNone(journal.find('check', 'doomed-order', 'tiny'))

    def test_manual_settle_blocks_a_released_roll_on_a_new_slip_but_allows_retry(self):
        run(self.ledger, 'settle', settlement('known-1'))
        with self.assertRaisesRegex(ValueError, 'already settled on slip first-slip'):
            run(self.ledger, 'settle', settlement('known-1', slip='second-handover'))
        totals = run(self.ledger, 'totals', {'order': 'freight-3'})
        self.assertEqual(['first-slip'], [s['slip'] for s in totals['statements']])
        retry = run(self.ledger, 'settle', settlement('known-1'))
        self.assertEqual('first-slip', retry['slip'])

    def test_settle_without_rolls_and_advance_alias_run_the_same_policy(self):
        # The normal entry is also reachable through an automatic settle request
        # (order + slip only; evidence was filed with inspect) and via advance.
        auto = run(self.ledger, 'settle', {'order': 'freight-3', 'slip': 'auto-slip'})
        self.assertEqual('auto-slip', auto['slip'])
        self.assertEqual(5930, auto['payout'])  # settle convention: receipt itself
        run(self.ledger, 'inspect', evidence('late-2', grade=2))
        advanced = run(self.ledger, 'advance',
                      {'order': 'freight-3', 'slip': 'advance-slip'})
        self.assertEqual('signed', advanced['state'])
        self.assertEqual(['late-2'], advanced['selected'])
        self.assertEqual(5085, advanced['receipt']['payout'])
        self.assertIn('advance', COMMANDS)
        self.assertIn('dispatch', COMMANDS)

    def test_dispatch_is_exposed_over_http_and_retries_read_the_voucher(self):
        ledger = accounts(self)
        ready(ledger)
        with server('127.0.0.1', 0, ledger) as worker:
            thread = Thread(target=worker.serve_forever, kwargs={'poll_interval': .01})
            thread.start()
            try:
                def post(action, data):
                    conn = HTTPConnection(*worker.server_address, timeout=2)
                    try:
                        conn.request('POST', f'/desk/{action}', json.dumps(data),
                                    {'Content-Type': 'application/json'})
                        response = conn.getresponse()
                        return response.status, json.loads(response.read())
                    finally:
                        conn.close()

                self.assertIn('dispatch', COMMANDS)
                conn = HTTPConnection(*worker.server_address, timeout=2)
                try:
                    conn.request('GET', '/routes')
                    routes = json.loads(conn.getresponse().read())
                finally:
                    conn.close()
                self.assertIn('/desk/dispatch', routes['post'])

                body = dict(incoming(), slip='http-wave-1', checks=[evidence()])
                status, signed = post('dispatch', body)
                self.assertEqual(200, status)
                self.assertEqual('signed', signed['state'])
                self.assertEqual(5930, signed['receipt']['payout'])
                status, retry = post('dispatch', body)
                self.assertEqual(200, status)
                self.assertEqual('confirmed', retry['state'])
                self.assertEqual(signed['receipt']['fingerprint'], retry['receipt']['fingerprint'])
            finally:
                worker.shutdown()
                thread.join(timeout=2)


if __name__ == '__main__':
    unittest.main()
