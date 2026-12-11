import unittest

from rolltally.agreement import report
from rolltally.notices import (compare_cards, exposure_by_lot, issue, open_pack, pack_cards, preserved_card,
                               price_change, review_card_window)
from rolltally.ratings import digest
from tests.yard import card_body, ordinary


class TestNotices(unittest.TestCase):
    def setUp(self):
        self.audit = report(ordinary())
        self.card = issue(card_body(self.audit))['card']

    def test_exact_threshold_matches_the_contract(self):
        at = issue(card_body(dict(self.audit, kappa='3/4')))
        lower = issue(card_body(dict(self.audit, kappa='749/1000')))
        self.assertEqual('active', at['state'])
        self.assertEqual('blocked', lower['state'])
        self.assertEqual('3/4', at['card']['kappa'])
        self.assertEqual('blocked', issue(card_body(dict(self.audit, kappa=None)))['state'])

    def test_reject_out_of_range_agreement_and_ascending_rates(self):
        with self.assertRaisesRegex(ValueError, 'cannot exceed'):
            issue(card_body(dict(self.audit, kappa='11/10')))
        with self.assertRaisesRegex(ValueError, 'must not rise'):
            issue(card_body(self.audit, rates=(10, 20, 1)))
        with self.assertRaises(ValueError):
            issue(card_body(dict(self.audit, kappa=True)))

    def test_reconnected_card_verifies_digest_and_canonical_rational(self):
        self.assertEqual(self.card, preserved_card(self.card))
        with self.assertRaisesRegex(ValueError, 'fingerprint mismatch'):
            preserved_card(dict(self.card, fee=91))
        reencoded = {key: value for key, value in self.card.items() if key != 'fingerprint'}
        reencoded['kappa'] = '6/8'
        with self.assertRaisesRegex(ValueError, 'agreement floor'):
            preserved_card(dict(reencoded, fingerprint=digest(reencoded)))

    def test_mailer_deduplicates_equal_cards_and_looks_up_only_requested_revision(self):
        second = issue(card_body(dict(self.audit, revision='yard-z')))['card']
        first = pack_cards({'cards': [second, self.card, second]})
        self.assertEqual([self.card, second], first['cards'])
        self.assertEqual(first, pack_cards({'cards': [self.card, second]}))
        self.assertEqual(second, open_pack(dict(first, revision='yard-z'))['card'])
        self.assertIsNone(open_pack(dict(first, revision='unseen'))['card'])
        with self.assertRaisesRegex(ValueError, 'manifest'):
            open_pack(dict(first, revision='yard-z', manifest='changed'))

    def test_mailer_rejects_two_cards_for_same_revision(self):
        alternative = issue(card_body(self.audit, fee=120))['card']
        with self.assertRaisesRegex(ValueError, 'two incompatible rate cards'):
            pack_cards({'cards': [self.card, alternative]})

    def test_rate_change_counts_fixed_fee_once_and_checks_window_overlap(self):
        candidate = issue(card_body(dict(self.audit, revision='late', start=11, end=15), fee=200,
                                    rates=(4410, 2990, 1700)))['card']
        body = {'previous': self.card, 'current': candidate, 'grade_units': [2, 3, 1]}
        self.assertFalse(compare_cards(body)['windows_overlap'])
        change = price_change(body)
        self.assertEqual((35, -75), (change['gross_delta'], change['for_one_transfer']))
        self.assertEqual(-20*3, change['bands'][1]['current'] - change['bands'][1]['previous'])

    def test_lot_exposure_reports_cost_floor_and_card_window_boundary(self):
        alternate = issue(card_body(self.audit, fee=9999))['card']
        exposure = exposure_by_lot({'previous': self.card, 'current': alternate, 'lots': [
            {'lot': 'one-piece', 'grade_units': [0, 1, 0]}, {'lot': 'three-pieces', 'grade_units': [3, 0, 0]}]})
        self.assertEqual([2920, None], exposure['lots'][0]['release_net'])
        self.assertEqual([12960, 3051], exposure['lots'][1]['release_net'])
        self.assertEqual(0, review_card_window({'card': self.card, 'day': 9})['day_gap'])
        self.assertEqual('after', review_card_window({'card': self.card, 'day': 10})['calibration_window'])

    def test_pack_with_rehashed_payload_still_rejects_bad_audit_stamp(self):
        image = {key: value for key, value in self.card.items() if key != 'fingerprint'}
        image['stamp'] = 'a'*63
        with self.assertRaisesRegex(ValueError, 'audit stamp'):
            preserved_card(dict(image, fingerprint=digest(image)))
        with self.assertRaisesRegex(ValueError, 'audit stamp'):
            issue(card_body(dict(self.audit, stamp='network-upload-instead-of-stamp')))

    def test_lot_exposure_does_not_silently_overwrite_conflicting_mix(self):
        first = {'lot': 'paper-sale-4', 'grade_units': [1, 0, 0]}
        other = dict(first, grade_units=[0, 1, 0])
        payload = {'previous': self.card, 'current': self.card, 'lots': [first, other]}
        with self.assertRaisesRegex(ValueError, 'weights disagree'):
            exposure_by_lot(payload)
