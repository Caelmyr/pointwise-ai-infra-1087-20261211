from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import unittest

from rolltally.agreement import report
from rolltally.archives import Clash, Ledger, Missing, compare_mailers, inspect_mailer
from rolltally.ratings import digest
from rolltally.station import run
from tests.yard import accounts, archived_duplicate, card_body, evidence, ordinary, ready, settlement


class TestArchives(unittest.TestCase):
    def setUp(self):
        self.ledger = accounts(self)
        self.card = ready(self.ledger)
        self.query = {'order': 'freight-3'}

    def test_pinned_rate_and_receipt_are_reopened_after_another_card_activates(self):
        issued = run(self.ledger, 'settle', settlement('known-1'))
        alternative = dict(report(ordinary()), revision='new-version')
        second = run(self.ledger, 'activate', card_body(alternative, fee=31, rates=(9000, 8000, 7000)))['card']
        self.assertNotEqual(second['fingerprint'], issued['card'])
        restarted = Ledger(self.ledger.filename)
        self.assertEqual(self.card, run(restarted, 'card', {'revision': 'yard-2'}))
        self.assertEqual(issued, run(restarted, 'receipt', dict(self.query, slip='first-slip')))
        self.assertEqual(5930, run(restarted, 'totals', self.query)['paid'])

    def test_signed_mail_checker_rejects_foreign_evidence_even_if_mailer_rehashed(self):
        run(self.ledger, 'settle', settlement('known-1'))
        actual = run(self.ledger, 'mailer', self.query)
        self.assertEqual(5930, inspect_mailer(actual)['payout'])
        with self.assertRaisesRegex(ValueError, 'manifest'):
            inspect_mailer(dict(actual, manifest='changed'))
        changed = {key: value for key, value in actual.items() if key != 'manifest'}
        changed['checks'] = [dict(actual['checks'][0], independent='unknown-reference')]
        with self.assertRaisesRegex(ValueError, 'no corresponding bench inspection'):
            inspect_mailer(dict(changed, manifest=digest(changed)))

    def test_pages_follow_actual_bound_cursor_and_are_strictly_scoped(self):
        run(self.ledger, 'inspect', evidence('late-2', grade=2))
        run(self.ledger, 'settle', settlement('late-2', slip='b-later'))
        run(self.ledger, 'settle', settlement('known-1', slip='a-earlier'))
        beginning = run(self.ledger, 'receipts', dict(self.query, limit=1))
        self.assertEqual('a-earlier', beginning['after'])
        second = run(self.ledger, 'receipts', dict(self.query, limit=1, after=beginning['after']))
        self.assertEqual(['b-later'], [entry['slip'] for entry in second['records']])
        self.assertIsNone(second['after'])
        with self.assertRaises(Missing):
            run(self.ledger, 'receipts', dict(self.query, after='a-foreign'))

    def test_compare_envelopes_tracks_cash_and_added_slip(self):
        old = run(self.ledger, 'mailer', self.query)
        result = run(self.ledger, 'settle', settlement('known-1'))
        newer = run(self.ledger, 'mailer', self.query)
        diff = compare_mailers({'earlier': old, 'later': newer})
        self.assertEqual(['first-slip'], diff['added'])
        self.assertEqual([], diff['replaced'])
        self.assertEqual(result['payout'], diff['paid_delta'])

    def test_same_revision_cannot_be_overwritten_by_competing_scale(self):
        gate = Barrier(2)
        control = dict(report(ordinary()), revision='linked-new')

        def attempt(amount):
            gate.wait(timeout=2)
            try:
                activated = run(self.ledger, 'activate', card_body(control, fee=amount))
                return activated['card']['fee']
            except Clash:
                return None

        with ThreadPoolExecutor(2) as simultaneous:
            outcomes = list(simultaneous.map(attempt, [39, 41]))
        self.assertEqual(1, outcomes.count(None))
        committed = run(self.ledger, 'card', {'revision': 'linked-new'})
        self.assertIn(committed['fee'], outcomes)

    def test_close_register_preserves_duplicate_exception_for_accounting(self):
        run(self.ledger, 'settle', settlement('known-1'))
        archived_duplicate(self.ledger, self.card, 'other-entry')
        audit = run(self.ledger, 'register-close', {'orders': ['freight-3', 'freight-3']})
        self.assertEqual(1, len(audit['orders']))
        self.assertTrue(audit['requires_review'])
        self.assertEqual('known-1', audit['orders'][0]['multiple_uses'][0]['roll'])
        self.assertEqual(11860, audit['payout'])

    def test_ledger_rollback_does_not_leave_an_incomplete_write(self):
        with self.assertRaises(RuntimeError):
            with self.ledger.open(modify=True) as journal:
                journal.put('temporary', 'stage', 'first', {'units': 12})
                raise RuntimeError('interrupt before confirmation')
        audit = run(self.ledger, 'store-check', {})
        self.assertEqual({'card': 1, 'check': 1, 'order': 1}, audit['buckets'])
        self.assertEqual('sound', audit['state'])
        self.assertEqual(['ok'], audit['integrity'])

    def test_snapshot_rejects_relabelled_physical_evidence_in_same_mail(self):
        run(self.ledger, 'settle', settlement('known-1'))
        shipped = run(self.ledger, 'mailer', self.query)
        changed = {key: value for key, value in shipped.items() if key != 'manifest'}
        changed['checks'] = [dict(shipped['checks'][0], grade=2)]
        with self.assertRaisesRegex(ValueError, 'no corresponding bench inspection'):
            inspect_mailer(dict(changed, manifest=digest(changed)))
        self.assertEqual(5930, inspect_mailer(shipped)['payout'])
