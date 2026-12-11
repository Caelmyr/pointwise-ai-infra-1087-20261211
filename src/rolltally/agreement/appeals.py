"""Follow unchanged reference specimens through a regrade appeal."""
from fractions import Fraction

from ..ratings import GRADES, Study, required


def rank_displacement(body):
    prior = Study.load(required(body, 'prior'))
    repeat = Study.load(required(body, 'repeat'))
    first = {item.uid: item for item in prior.roster() if prior.current(item)}
    second = {item.uid: item for item in repeat.roster() if repeat.current(item)}
    paired = []
    rejected = []
    for identity in sorted(first.keys() & second.keys()):
        a, b = first[identity], second[identity]
        if (a.reference, a.station, a.weight) != (b.reference, b.station, b.weight):
            rejected.append(identity)
            continue
        previous = abs(a.predicted - a.reference)
        current = abs(b.predicted - a.reference)
        paired.append({'uid': identity, 'reference': a.reference, 'weight': a.weight,
                       'before': a.predicted, 'after': b.predicted, 'delta': current - previous})
    weight = sum(result['weight'] for result in paired)
    delta = sum(result['weight']*result['delta'] for result in paired)
    return {'rechecked': paired, 'incomparable': rejected, 'initial_only': sorted(first.keys()-second.keys()),
            'repeat_only': sorted(second.keys()-first.keys()), 'changed_error': str(Fraction(delta, weight)) if weight else None}


def estimate_pressure(body):
    """Show the rate and direction of blind regrades per assigned grade."""
    study = Study.load(body)
    bins = {key: [0, 0, 0] for key in GRADES}
    for row in study.roster():
        if study.current(row):
            bins[row.predicted][row.reference] += row.weight
    findings = []
    for assigned, verified in bins.items():
        observed = sum(verified)
        under = sum(verified[assigned+1:])
        over = sum(verified[:assigned])
        findings.append({'grade': assigned, 'mass': observed, 'regrade_up': under, 'regrade_down': over,
                         'regrade_rate': str(Fraction(over+under, observed)) if observed else None})
    return {'revision': study.revision, 'pressure': findings}
