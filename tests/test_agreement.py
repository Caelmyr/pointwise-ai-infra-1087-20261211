from fractions import Fraction
import unittest

from rolltally.agreement import (compare_terminals, estimate_pressure, incidents, rank_displacement,
                                 report, route_errors, terminal_quality, weighted_kappa)
from tests.yard import blind, ordinary, study


class TestAgreement(unittest.TestCase):
    def test_chance_expected_uses_cross_products_of_grade_marginals(self):
        cells = [[2, 1, 0], [0, 0, 0], [0, 0, 1]]
        self.assertEqual(Fraction(5, 6), weighted_kappa(cells))
        result = report(study(blind('a', weight=2), blind('b', 0, 1), blind('c', 2, 2)))
        self.assertEqual(('5/6', 4), (result['kappa'], result['weight']))

    def test_asymmetric_disagreement_keeps_endpoint_quadratic_penalty(self):
        mild = weighted_kappa([[6, 1, 0], [0, 6, 0], [0, 0, 6]])
        severe = weighted_kappa([[6, 0, 1], [0, 6, 0], [0, 0, 6]])
        self.assertLess(severe, mild)
        self.assertNotEqual(1, mild)

    def test_all_padding_stays_unsupported_at_each_terminal(self):
        view = study(blind('unused', None, None, weight=0, state='padding'))
        summary = report(view)
        self.assertIsNone(summary['kappa'])
        self.assertEqual(0, summary['weight'])
        self.assertEqual(['ramp-c'], incidents(view)['unsupported'])

    def test_empty_reference_class_has_no_undergrade_rate(self):
        view = terminal_quality(study(blind('seen-a', 0, 0), blind('seen-b', 0, 1)))
        buckets = view['terminals'][0]['grades']
        self.assertEqual('0', buckets[0]['undergrade_rate'])
        self.assertIsNone(buckets[1]['undergrade_rate'])
        self.assertIsNone(buckets[2]['undergrade_rate'])
        pressure = estimate_pressure(study(blind('seen-c', 2, 0)))['pressure']
        self.assertEqual((1, '1'), (pressure[0]['regrade_up'], pressure[0]['regrade_rate']))
        self.assertIsNone(pressure[1]['regrade_rate'])

    def test_padding_train_and_windows_do_not_change_operational_score(self):
        good = [blind('x1', 0, 0), blind('x2', 2, 2)]
        contaminated = [*good, blind('padding', None, None, weight=0, state='padding'),
                        blind('training', 2, 0, weight=900, state='practice'),
                        blind('future', 2, 0, weight=900, day=10), blind('prior', 2, 0, revision='old', weight=200)]
        result = report(study(*contaminated))
        self.assertEqual(('1', 2), (result['kappa'], result['weight']))
        self.assertEqual({'weight': 2, 'key': 'original-file', 'kappa': '1'}, result['files'][0])

    def test_huge_integer_weights_do_not_float_round_agreement_to_one(self):
        count = 2**62
        cells = [[count, 1, 0], [0, 0, 0], [0, 0, count]]
        result = weighted_kappa(cells)
        self.assertEqual(Fraction(1) - Fraction(2*count+1, 8*count**2+6*count+1), result)
        self.assertLess(result, 1)

    def test_terminal_diff_keeps_scope_and_unsupported_baseline(self):
        before = study(blind('a', station='old'), blind('c', station='shared'))
        after = study(blind('a', station='new'), blind('c', 1, 0, station='shared'))
        outputs = compare_terminals({'previous': before, 'current': after})['findings']
        self.assertEqual(['added', 'removed', 'unsupported'], [row['state'] for row in outputs])
        self.assertIsNone(outputs[2]['kappa_delta'])
        self.assertEqual([{'grade': 1, 'undergraded_delta': 1}], outputs[2]['changes'])

    def test_appeal_compares_only_unchanged_reference_and_weight(self):
        first = study(blind('occur', 2, 0, weight=5), blind('shifted', 1, 1), blind('old'))
        later = study(blind('occur', 2, 1, weight=5), blind('shifted', 2, 2), blind('new'))
        result = rank_displacement({'prior': first, 'repeat': later})
        self.assertEqual(('-1', ['shifted']), (result['changed_error'], result['incomparable']))
        self.assertEqual((['old'], ['new']), (result['initial_only'], result['repeat_only']))

    def test_work_queue_distinguishes_false_clear_and_false_downgrade(self):
        source = study(blind('under', 2, 0, weight=3), blind('over', 0, 2, weight=2))
        queue = route_errors(source)['inspection_queue']
        self.assertEqual([(0, 0, 2), (2, 3, 0)], [(row['grade'], row['false_clear'], row['false_downgrade']) for row in queue])
        self.assertEqual([{'station': 'ramp-c', 'floor_to_ceiling': 2, 'ceiling_to_floor': 3}], incidents(source)['incidents'])
        self.assertNotEqual('1', report(ordinary())['kappa'])

    def test_constant_grade_never_claims_perfect_chance_corrected_agreement(self):
        body = study(blind('first', 2, 2, weight=3), blind('second', 2, 2, weight=7))
        calculated = report(body)
        self.assertEqual(10, calculated['weight'])
        self.assertIsNone(calculated['kappa'])
        self.assertEqual(10, calculated['files'][0]['weight'])
        self.assertEqual('0', estimate_pressure(body)['pressure'][2]['regrade_rate'])

    def test_appeal_returns_unsupported_if_every_identity_changes(self):
        left = study(blind('recheck', 0, 0, station='dock-a', weight=2))
        right = study(blind('recheck', 0, 2, station='dock-b', weight=2))
        comparison = rank_displacement({'prior': left, 'repeat': right})
        self.assertEqual([], comparison['rechecked'])
        self.assertEqual(['recheck'], comparison['incomparable'])
        self.assertIsNone(comparison['changed_error'])
