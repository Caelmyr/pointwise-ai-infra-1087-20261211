"""Compare calibration windows without treating missing bins as perfect agreement."""
from fractions import Fraction

from ..ratings import required
from .by_terminal import terminal_quality


def delta(previous, following):
    if previous is None or following is None:
        return None
    return str(Fraction(following) - Fraction(previous))


def compare_terminals(body):
    before = terminal_quality(required(body, 'previous'))
    after = terminal_quality(required(body, 'current'))
    old = {row['station']: row for row in before['terminals']}
    new = {row['station']: row for row in after['terminals']}
    findings = []
    for key in sorted(old.keys() | new.keys()):
        if key not in old or key not in new:
            findings.append({'station': key, 'state': 'added' if key in new else 'removed'})
            continue
        first, later = old[key], new[key]
        mismatches = []
        for grade, second in zip(first['grades'], later['grades'], strict=True):
            change = second['undergraded'] - grade['undergraded']
            if change:
                mismatches.append({'grade': grade['grade'], 'undergraded_delta': change})
        difference = delta(first['kappa'], later['kappa'])
        findings.append({'station': key, 'state': 'comparable' if difference is not None else 'unsupported',
                         'kappa_delta': difference, 'changes': mismatches})
    return {'previous': before['revision'], 'current': after['revision'], 'findings': findings}


def incidents(body):
    result = terminal_quality(body)
    terminals = result.pop('terminals')
    result['incidents'] = [{'station': station['station'], 'floor_to_ceiling': station['cells'][0][2],
                            'ceiling_to_floor': station['cells'][2][0]}
                           for station in terminals if station['jumped_endpoints']]
    result['unsupported'] = [place['station'] for place in terminals if place['kappa'] is None]
    return result
