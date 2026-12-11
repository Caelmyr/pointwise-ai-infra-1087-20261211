import unittest

from rolltally.ratings import Study, calendar_check, catalog, compare_intakes, trace_audits
from tests.yard import blind, ordinary, study


class TestRatings(unittest.TestCase):
    def test_reordered_packets_and_exact_retries_preserve_audit_stamp(self):
        first, next_row = blind('0010'), blind('0011', 1, 2)
        one = study(first, next_row)
        two = study(packets=[{'key': 'last', 'rows': [next_row]}, {'key': 'first', 'rows': [first, next_row]}])
        source, replay = Study.load(one), Study.load(two)
        self.assertEqual(source.stamp(), replay.stamp())
        self.assertEqual(1, replay.repeat)
        self.assertEqual(['0010', '0011'], [item.uid for item in replay.roster()])
        self.assertEqual({'accepted': 2}, catalog(replay)['disposition'])

    def test_conflicting_identity_rejected_even_outside_current_window(self):
        duplicate = blind('sample', day=3)
        later = dict(duplicate, predicted=2)
        with self.assertRaisesRegex(ValueError, 'conflicting audit identity sample'):
            Study.load(study(duplicate, later))

    def test_repeated_file_key_is_rejected_even_with_empty_rows(self):
        payload = study(packets=[{'key': 'report', 'rows': []}, {'key': 'report', 'rows': []}])
        with self.assertRaisesRegex(ValueError, 'duplicate file key'):
            Study.load(payload)

    def test_padding_practice_time_and_revision_have_distinct_dispositions(self):
        source = Study.load(study(blind('blank', None, None, state='padding', weight=0),
                                  blind('training', state='practice'), blind('older', day=3),
                                  blind('future', day=10), blind('currently', day=4), blind('previous', revision='past')))
        view = catalog(source)
        self.assertEqual({'padding': 1, 'practice': 1, 'before-window': 1, 'after-window': 1,
                          'accepted': 1, 'other-revision': 1}, view['disposition'])
        self.assertEqual(6, view['files'][0]['distinct_rows'])
        self.assertEqual(1, view['files'][0]['used'])

    def test_parser_refuses_non_integer_bool_and_invalid_padding(self):
        bad_rows = [blind('flag', weight=True), blind('grade', truth=False),
                    blind('dummy', None, None, state='padding', weight=1), blind('no-ordinal', truth=3)]
        for row in bad_rows:
            with self.subTest(row=row['uid']), self.assertRaises(ValueError):
                Study.load(study(row))

    def test_calendar_counts_inspections_and_preserves_unscheduled_arrivals(self):
        payload = {'study': ordinary([blind('bay-x', station='north', weight=14), blind('bay-y', station='west')]),
                   'calendar': [{'station': 'north', 'day': 7, 'minimum': 2},
                                {'station': 'south', 'day': 7, 'minimum': 1}]}
        found = calendar_check(payload)
        self.assertFalse(found['ready'])
        self.assertEqual(['underfilled', 'underfilled', 'unscheduled'], [row['state'] for row in found['sessions']])
        self.assertEqual(['bay-x'], found['sessions'][0]['observations'])
        self.assertEqual([], found['sessions'][1]['observations'])

    def test_search_preserves_first_file_and_absent_uid(self):
        piece = blind('u1', day=2)
        records = study(packets=[{'key': 'initial', 'rows': [piece]}, {'key': 'resend', 'rows': [piece]}])
        report = trace_audits({'study': records, 'uids': ['unseen', 'u1']})
        self.assertEqual({'uid': 'unseen', 'state': 'absent'}, report['traces'][0])
        self.assertEqual({'uid': 'u1', 'state': 'before-window', 'receipt_file': 'initial', 'record': piece},
                         report['traces'][1])

    def test_intake_diff_identifies_payload_fields_instead_of_just_new_hash(self):
        before = study(blind('gone'), blind('w1', 1, 0), blind('w2', 2, 2))
        after = study(blind('w2', 2, 2), blind('w1', 1, 1, weight=7), blind('new'))
        result = compare_intakes({'initial': before, 'refresh': after})
        self.assertEqual((['new'], ['gone']), (result['added'], result['removed']))
        self.assertEqual([{'uid': 'w1', 'fields': ['predicted', 'weight']}], result['altered'])
        self.assertNotEqual(result['prior_stamp'], result['current_stamp'])

    def test_calendar_rejects_conflicting_requirements_for_the_same_session(self):
        booking = {'station': 'ramp-c', 'day': 7, 'minimum': 1}
        payload = {'study': ordinary(), 'calendar': [booking, dict(booking, minimum=2)]}
        with self.assertRaisesRegex(ValueError, 'conflicting requirements'):
            calendar_check(payload)
        exact_replay = calendar_check({'study': ordinary(), 'calendar': [booking, booking]})
        self.assertTrue(exact_replay['ready'])
        self.assertEqual(1, len(exact_replay['sessions']))

    def test_duplicate_after_window_close_is_controlled_by_canonical_identity(self):
        first = blind('boundary', day=9)
        late = blind('late-window', day=10)
        arrived = Study.load(study(first, late, late))
        receipt = catalog(arrived)
        self.assertEqual(1, arrived.repeat)
        self.assertEqual(1, receipt['disposition']['accepted'])
        self.assertEqual(1, receipt['disposition']['after-window'])
        self.assertEqual(receipt['stamp'], Study.load(study(late, first)).stamp())
