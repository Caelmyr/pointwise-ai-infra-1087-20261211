import unittest

from rolltally.archives import Clash, Missing
from rolltally.receiving import bench_docket, bill, compare_arrivals, crate_queue
from rolltally.station import run
from tests.yard import accounts, evidence, incoming, ready, settlement


class TestReceiving(unittest.TestCase):
    def setUp(self):
        self.ledger = accounts(self)
        ready(self.ledger)
        self.query = {'order': 'freight-3'}

    def test_arrival_keeps_original_quantity_even_if_signed_order_retried(self):
        source = incoming()
        accepted = run(self.ledger, 'arrival', source)
        self.assertEqual({'known-1': 2, 'late-2': 3}, accepted['rolls'])
        retry = dict(source, rolls=list(reversed(source['rolls'])))
        self.assertEqual(accepted, run(self.ledger, 'arrival', retry))
        with self.assertRaises(Clash):
            run(self.ledger, 'arrival', dict(source, rolls=[{'roll': 'known-1', 'mass': 6}]))

    def test_refuses_foreign_rate_version_and_duplicate_physical_ids_inside_order(self):
        with self.assertRaises(Missing):
            run(self.ledger, 'arrival', incoming(revision='other-revision'))
        with self.assertRaisesRegex(ValueError, 'only occur once'):
            bill(dict(incoming(), rolls=[{'roll': 'same', 'mass': 1}]*2))
        with self.assertRaisesRegex(ValueError, 'empty receiving order'):
            bill(dict(incoming(), rolls=[]))

    def test_independent_bench_id_has_one_role_per_roll(self):
        with self.assertRaisesRegex(ValueError, 'bench reference'):
            run(self.ledger, 'inspect', dict(evidence('late-2'), independent='measure-known-1'))
        with self.assertRaisesRegex(ValueError, 'outside the arrival'):
            run(self.ledger, 'inspect', evidence('late-2', revision='next-revision'))
        grade_rows = run(self.ledger, 'grades', self.query)
        self.assertEqual(3, grade_rows['pending_units'])
        self.assertEqual({'grade': 1, 'rolls': 1, 'units': 2}, grade_rows['grades'][1])

    def test_floor_distinguishes_ready_awaiting_and_released_stages(self):
        first = run(self.ledger, 'floor', self.query)
        self.assertEqual(['ready', 'awaiting-check'], [row['state'] for row in first['rolls']])
        run(self.ledger, 'settle', settlement('known-1'))
        run(self.ledger, 'inspect', evidence('late-2', grade=2))
        second = run(self.ledger, 'floor', self.query)
        self.assertEqual(['released', 'ready'], [row['state'] for row in second['rolls']])
        self.assertEqual((2, 3), (second['released_units'], second['waiting_units']))
        self.assertEqual(['first-slip'], second['rolls'][0]['slips'])

    def test_crane_records_unreleased_extra_and_wrong_mass(self):
        run(self.ledger, 'settle', settlement('known-1'))
        load = [{'roll': 'known-1', 'transfer': 'lift-a', 'units': 1},
                {'roll': 'late-2', 'transfer': 'lift-b', 'units': 3},
                {'roll': 'external', 'transfer': 'lift-c', 'units': 2}]
        view = run(self.ledger, 'crane-check', dict(self.query, picks=load+[load[0]]))
        self.assertEqual(['not-in-order', 'wrong-units', 'unreleased'], [row['reason'] for row in view['problems']])
        self.assertEqual(1, view['problems'][1]['observed'])
        self.assertEqual([], view['matched'])

    def test_crane_pick_is_only_valid_after_release_and_exact_units(self):
        sent = {'roll': 'known-1', 'transfer': 'attachment', 'units': 2}
        self.assertEqual('unreleased', run(self.ledger, 'crane-check', dict(self.query, picks=[sent]))['problems'][0]['reason'])
        run(self.ledger, 'settle', settlement('known-1'))
        self.assertEqual('not-picked', run(self.ledger, 'crane-check', dict(self.query, picks=[]))['problems'][0]['reason'])
        self.assertEqual(['known-1'], run(self.ledger, 'crane-check', dict(self.query, picks=[sent]))['matched'])

    def test_recheck_distinguishes_older_paperwork_from_absent(self):
        queue = run(self.ledger, 'recheck', dict(self.query, older_than=13))['queue']
        self.assertEqual(['old-bench-check', 'missing-bench-check'], [item['reason'] for item in queue])
        self.assertEqual(12, queue[0]['day'])
        self.assertEqual(3, queue[1]['units'])

    def test_warehouse_docket_reports_missing_evidence_and_reweighed_rolls(self):
        original = incoming()
        check = evidence()
        result = bench_docket({'arrival': original, 'checks': [check, check]})
        self.assertEqual((['known-1'], ['late-2'], 2), (result['ready'], result['missing'], result['reviewed_units']))
        altered = dict(original, rolls=[{'roll': 'known-1', 'mass': 4}, {'roll': 'added', 'mass': 3}])
        delta = compare_arrivals({'earlier': original, 'later': altered})
        self.assertEqual((['added'], ['late-2']), (delta['new_rolls'], delta['missing_rolls']))
        self.assertEqual([{'roll': 'known-1', 'old_units': 2, 'new_units': 4}], delta['reweighed'])
        self.assertTrue(delta['same_rate_card'])
        arrival = crate_queue({'orders': [original, original], 'docket': ['freight-3', 'freight-missing']})
        self.assertEqual(['freight-missing'], arrival['unmatched'])

    def test_crane_transfer_cannot_be_reassigned_to_another_roll(self):
        original = {'roll': 'known-1', 'transfer': 'lift-stub', 'units': 2}
        changed = dict(original, roll='late-2')
        with self.assertRaisesRegex(ValueError, 'conflicting crane transfer'):
            run(self.ledger, 'crane-check', dict(self.query, picks=[original, changed]))
        self.assertEqual(0, run(self.ledger, 'floor', self.query)['released_units'])

    def test_docket_refuses_a_valid_independent_check_from_a_foreign_order(self):
        payload = {'arrival': incoming(), 'checks': [evidence(order='alternate-bay')]}
        with self.assertRaisesRegex(ValueError, 'does not identify this docket'):
            bench_docket(payload)
        pending = bench_docket({'arrival': incoming(), 'checks': []})
        self.assertEqual([], pending['ready'])
        self.assertEqual(['known-1', 'late-2'], pending['missing'])
        self.assertEqual(0, pending['reviewed_units'])
