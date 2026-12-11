"""Materialize the result of a physically released order or supplement."""
from ..ratings import code, digest, required, shelf


def payout(standing, order, inspections, body):
    slip = code(required(body, 'slip'), 'settlement slip')
    rolls = sorted(code(roll, 'roll identity') for roll in shelf(required(body, 'rolls'), 'settlement rolls'))
    if not rolls or len(set(rolls)) != len(rolls):
        raise ValueError('supply distinct rolls for the settlement')
    entries = []
    for roll in rolls:
        if roll not in order['rolls'] or roll not in inspections:
            raise ValueError(f'roll {roll} is awaiting an independent inspection')
        physical = inspections[roll]
        mass, grade = order['rolls'][roll], physical['grade']
        entries.append({'roll': roll, 'mass': mass, 'grade': grade, 'check': physical['independent'],
                        'cents': standing['rates'][grade]*mass})
    gross = sum(entry['cents'] for entry in entries)
    if gross < standing['fee']:
        raise ValueError('payout would not cover the handling fee')
    fixed = {'order': order['order'], 'slip': slip, 'revision': standing['revision'],
             'card': standing['fingerprint'], 'rolls': entries,
             'gross': gross, 'fee': standing['fee'], 'payout': gross-standing['fee']}
    return dict(fixed, fingerprint=digest(fixed))
