"""Original receiving order and independently signed physical roll inspections."""
from ..ratings import code, number, required, shelf


def bill(data):
    order = code(required(data, 'order'), 'receiving order')
    revision = code(required(data, 'revision'), 'card revision')
    rolls = shelf(required(data, 'rolls'), 'order rolls')
    accepted = {}
    for row in rolls:
        identity = code(required(row, 'roll'), 'roll identity')
        mass = number(required(row, 'mass'), 'billable units', 1, 10**6)
        if identity in accepted:
            raise ValueError('a roll can only occur once in the receiving order')
        accepted[identity] = mass
    if not accepted:
        raise ValueError('empty receiving order')
    return {'order': order, 'revision': revision, 'rolls': accepted}


def inspection(data):
    return {'order': code(required(data, 'order'), 'receiving order'),
            'roll': code(required(data, 'roll'), 'roll identity'),
            'revision': code(required(data, 'revision'), 'card revision'),
            'independent': code(required(data, 'independent'), 'inspection reference'),
            'grade': number(required(data, 'grade'), 'verified grade', 0, 2),
            'day': number(required(data, 'day'), 'inspection day')}
