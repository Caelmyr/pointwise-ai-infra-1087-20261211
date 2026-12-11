"""Verify physically independent bench work against a signed arrival."""
from ..ratings import GRADES


def can_file(order, evidence, existing):
    if evidence['revision'] != order['revision'] or evidence['roll'] not in order['rolls']:
        raise ValueError('inspection is outside the arrival order')
    for row in existing:
        reference_matches = row['independent'] == evidence['independent']
        if reference_matches and row['roll'] != evidence['roll']:
            raise ValueError('a bench reference cannot be used for another roll')


def reviewed_grade_totals(order, inspected):
    bands = {grade: {'rolls': 0, 'units': 0} for grade in GRADES}
    for candidate in inspected:
        band = bands[candidate['grade']]
        band['rolls'] += 1
        band['units'] += order['rolls'][candidate['roll']]
    all_units = sum(order['rolls'].values())
    pending_units = all_units - sum(row['units'] for row in bands.values())
    return {'order': order['order'], 'grades': [{'grade': grade, **bands[grade]} for grade in GRADES],
            'pending_units': pending_units}


def reopen_queue(order, checked, older_than):
    """List still-missing paperwork and old evidence for a supervisor's review."""
    review = {item['roll']: item for item in checked}
    queue = []
    for identity, units in sorted(order['rolls'].items()):
        slip = review.get(identity)
        if slip is None:
            queue.append({'roll': identity, 'units': units, 'reason': 'missing-bench-check'})
        elif slip['day'] < older_than:
            queue.append({'roll': identity, 'units': units, 'reason': 'old-bench-check', 'day': slip['day']})
    return {'order': order['order'], 'older_than': older_than, 'queue': queue}
