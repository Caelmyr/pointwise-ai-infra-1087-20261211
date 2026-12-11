"""Three-grade disagreement accounting for independent blind pair reviews."""
from fractions import Fraction

from ..ratings import GRADES, Study


def histogram(rows):
    cells = [[0, 0, 0] for _ in GRADES]
    for row in rows:
        cells[row.reference][row.predicted] += row.weight
    return cells


def weighted_kappa(cells):
    rows = [sum(row) for row in cells]
    columns = [sum(cells[i][j] for i in GRADES) for j in GRADES]
    observed = sum((i - j)**2 * cells[i][j] for i in GRADES for j in GRADES)
    expected = sum((i - j)**2 * rows[i] * columns[j] for i in GRADES for j in GRADES)
    return None if expected == 0 else 1 - Fraction(sum(rows)*observed, expected)


def report(body):
    audit = Study.load(body)
    parts = []
    for key, rows in audit.files:
        cells = histogram(row for row in rows if audit.current(row))
        count = sum(map(sum, cells))
        score = weighted_kappa(cells)
        parts.append((key, count, score))
    included = [(weight, score) for _, weight, score in parts if score is not None]
    support = sum(weight for weight, _ in included)
    combined = sum((weight*score for weight, score in included), start=Fraction()) / support if support else None
    return {'revision': audit.revision, 'start': audit.start, 'end': audit.end,
            'stamp': audit.stamp(), 'kappa': str(combined) if combined is not None else None,
            'weight': sum(weight for _, weight, _ in parts),
            'files': [{'key': key, 'weight': weight, 'kappa': str(score) if score is not None else None}
                      for key, weight, score in parts]}
