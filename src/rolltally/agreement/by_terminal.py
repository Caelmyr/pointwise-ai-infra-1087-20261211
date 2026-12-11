"""Retain severity direction and unsupported grades in terminal audits."""
from collections import defaultdict
from fractions import Fraction

from ..ratings import GRADES, Study
from .weighted import histogram, weighted_kappa


def error_budget(cells):
    stats = []
    for level in GRADES:
        band = cells[level]
        weight = sum(band)
        too_light = sum(band[:level])
        too_serious = sum(band[level+1:])
        stats.append({'grade': level, 'weight': weight, 'same': band[level],
                      'undergraded': too_light, 'overgraded': too_serious,
                      'undergrade_rate': str(Fraction(too_light, weight)) if weight else None})
    return stats


def terminal_quality(body):
    study = Study.load(body)
    queues = defaultdict(list)
    for row in study.roster():
        queues[row.station]
        if study.current(row):
            queues[row.station].append(row)
    terminals = []
    for key, cohort in sorted(queues.items()):
        counts = histogram(cohort)
        score = weighted_kappa(counts)
        terminals.append({'station': key, 'grades': error_budget(counts), 'cells': counts,
                          'roll_count': len(cohort), 'jumped_endpoints': counts[0][2]+counts[2][0],
                          'kappa': None if score is None else str(score)})
    return {'revision': study.revision, 'stamp': study.stamp(), 'terminals': terminals}


def route_errors(body):
    quality = terminal_quality(body)
    work = []
    for terminal in quality['terminals']:
        for grade in terminal['grades']:
            if grade['undergraded'] or grade['overgraded']:
                work.append({'station': terminal['station'], 'grade': grade['grade'],
                             'false_clear': grade['undergraded'], 'false_downgrade': grade['overgraded']})
    return {'revision': quality['revision'], 'inspection_queue': work}
