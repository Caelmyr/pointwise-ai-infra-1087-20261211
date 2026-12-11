import unittest

from rolltally.archives import Clash
from rolltally.payments import cash_exposure, compare_books, deposit_accounts, proceeds_by_grade, statement_totals, verify_receipt
from rolltally.ratings import digest
from rolltally.station import run
from tests.yard import accounts, archived_duplicate, evidence, ready, settlement


class TestPayments(unittest.TestCase):
    def setUp(self):
        self.ledger = accounts(self)
        self.card = ready(self.ledger)
        self.first = run(self.ledger, 'settle', settlement('known-1'))
        self.query = {'order': 'freight-3'}

    def test_paid_units_use_physical_grade_and_card_rate(self):
        receipt = self.first
        self.assertEqual((6020, 90, 5930), (receipt['gross'], receipt['fee'], receipt['payout']))
        self.assertEqual({'roll': 'known-1', 'mass': 2, 'grade': 1, 'check': 'measure-known-1', 'cents': 6020},
                         receipt['rolls'][0])
        self.assertEqual(self.first, verify_receipt(self.first))

    def test_failed_multi_roll_settlement_leaves_no_partial_account_entry(self):
        with self.assertRaisesRegex(ValueError, 'awaiting an independent inspection'):
            run(self.ledger, 'settle', settlement('known-1', 'late-2', slip='mixed'))
        self.assertEqual([self.first], run(self.ledger, 'totals', self.query)['statements'])

    def test_same_slip_retries_but_cannot_be_replaced_by_different_roll(self):
        run(self.ledger, 'inspect', evidence('late-2', grade=2))
        exact = run(self.ledger, 'settle', settlement('known-1'))
        self.assertEqual(exact, self.first)
        with self.assertRaises(Clash):
            run(self.ledger, 'settle', settlement('late-2'))
        self.assertEqual(5930, run(self.ledger, 'totals', self.query)['paid'])

    def test_audit_flags_double_use_inside_two_distinct_cash_receipts(self):
        later = archived_duplicate(self.ledger, self.card, 'subsequent')
        result = statement_totals([self.first, later, self.first])
        self.assertEqual(11860, result['payout'])
        self.assertEqual([{'order': 'freight-3', 'roll': 'known-1', 'slips': ['first-slip', 'subsequent']}],
                         result['duplicate_rolls'])

    def test_statement_verification_rejects_changed_amount_or_duplicate_roll(self):
        incorrect = dict(self.first, payout=1)
        with self.assertRaisesRegex(ValueError, 'do not reconcile'):
            verify_receipt(incorrect)
        changed = {key: value for key, value in self.first.items() if key != 'fingerprint'}
        changed['rolls'] = self.first['rolls']*2
        with self.assertRaisesRegex(ValueError, 'names one roll twice'):
            verify_receipt(dict(changed, fingerprint=digest(changed)))
        with self.assertRaisesRegex(ValueError, 'fingerprint mismatch'):
            verify_receipt(dict(self.first, revision='old-archive'))

    def test_two_deposits_match_one_settlement_with_bank_retransmission(self):
        shared = {'order': 'freight-3', 'slip': 'first-slip'}
        first = dict(shared, transfer='bank-x', cents=2030)
        second = dict(shared, transfer='bank-y', cents=3900)
        matched = deposit_accounts({'receipts': [self.first], 'deposits': [first, second, second]})
        self.assertTrue(matched['reconciled'])
        self.assertEqual(5930, matched['received'])
        incomplete = deposit_accounts({'receipts': [self.first], 'deposits': [first]})
        self.assertEqual('amount-differs', incomplete['unmatched'][0]['reason'])
        self.assertEqual(2030, incomplete['unmatched'][0]['received'])

    def test_cash_exposure_and_grade_report_report_signed_net(self):
        banded = proceeds_by_grade({'receipts': [self.first]})
        self.assertEqual(5930, banded['net'])
        self.assertEqual({'grade': 1, 'units': 2, 'cents': 6020, 'order_count': 1}, banded['grades'][1])
        self.assertEqual(70, cash_exposure({'receipts': [self.first], 'limit': 6000})['available'])
        self.assertEqual(430, cash_exposure({'receipts': [self.first], 'limit': 5500})['over'])

    def test_accounts_export_diff_preserves_missing_transfer_identity(self):
        result = compare_books({'posted': [self.first], 'received': []})
        self.assertEqual((5930, 0), (result['posted_total'], result['received_total']))
        self.assertEqual([{'order': 'freight-3', 'slip': 'first-slip', 'posted': self.first['fingerprint'],
                           'received': None}], result['changes'])

    def test_bank_transfer_identity_cannot_be_reused_for_another_amount(self):
        bank_file = {'order': 'freight-3', 'slip': 'first-slip', 'transfer': 'bank-8', 'cents': 1000}
        with self.assertRaisesRegex(ValueError, 'different reported values'):
            deposit_accounts({'receipts': [self.first], 'deposits': [bank_file, dict(bank_file, cents=1001)]})
        other = dict(bank_file, transfer='bank-x', slip='unknown-slip')
        result = deposit_accounts({'receipts': [self.first], 'deposits': [other]})
        self.assertEqual(['outstanding', 'unknown-slip'], [row['reason'] for row in result['unmatched']])
        self.assertFalse(result['reconciled'])

    def test_cross_order_settlement_names_are_separate_accounting_keys(self):
        other = {key: value for key, value in self.first.items() if key != 'fingerprint'}
        other['order'] = 'freight-4'
        other['payout'] = self.first['payout']
        repaired = dict(other, fingerprint=digest(other))
        summary = statement_totals([self.first, repaired])
        self.assertEqual(2, len(summary['slips']))
        self.assertEqual([], summary['duplicate_rolls'])
