"""Three-grade disagreement accounting for independent blind pair reviews.

The operational score is the quadratic weighted Cohen kappa computed on the
single global nine-cell (reference x predicted) review-weight matrix of the
batch that is inside the requested revision and day window.  The same
canonical identities therefore yield the same score whether the upload arrives
as one package, as uneven slices, shuffled, or with exact retransmissions.
"""
from fractions import Fraction

from ..ratings import GRADES, Study

FLOOR = Fraction(3, 4)


def histogram(rows):
    """Aggregate positive review weights into the nine grade-pair cells."""
    cells = [[0, 0, 0] for _ in GRADES]
    for row in rows:
        cells[row.reference][row.predicted] += row.weight
    return cells


def marginals(cells):
    """Global quality margins: reference (row) and card prediction (column)."""
    reference = [sum(row) for row in cells]
    predicted = [sum(cells[i][j] for i in GRADES) for j in GRADES]
    return reference, predicted


def distance_totals(cells):
    """Measured and chance-expected squared grade-distance weight.

    Measured distance sums ``(reference - predicted)**2 * cell weight``.
    The random expectation crosses the two sides' own global marginal quality
    masses (no per-file margins and no unweighted row counts).
    """
    reference, predicted = marginals(cells)
    observed = sum((i - j) ** 2 * cells[i][j] for i in GRADES for j in GRADES)
    expected = sum((i - j) ** 2 * reference[i] * predicted[j]
                   for i in GRADES for j in GRADES)
    return observed, expected


def weighted_kappa(cells):
    total = sum(map(sum, cells))
    observed, expected = distance_totals(cells)
    # Expected squared distance is zero only when every weighted pair sits on
    # one common diagonal grade; chance correction is then undefined and the
    # batch must stay unsupported rather than being approved by default.
    if expected == 0:
        return None
    return 1 - Fraction(total * observed, expected)


def report(body):
    audit = Study.load(body)

    # Per-file receipts stay available for station drill-down.  They are
    # diagnostics only: the approval score below is the global matrix score.
    files = []
    for key, rows in audit.files:
        cells = histogram(row for row in rows if audit.current(row))
        score = weighted_kappa(cells)
        files.append({'key': key, 'weight': sum(map(sum, cells)),
                      'kappa': str(score) if score is not None else None})

    # Canonical unique blind records (duplicate identities were collapsed at
    # intake) filtered by the fixed revision and inclusive day window.
    cells = histogram(row for row in audit.roster() if audit.current(row))
    support = sum(map(sum, cells))
    observed, expected = distance_totals(cells)
    score = weighted_kappa(cells)
    return {'revision': audit.revision, 'start': audit.start, 'end': audit.end,
            'stamp': audit.stamp(), 'kappa': str(score) if score is not None else None,
            'weight': support, 'cells': cells,
            'observed_distance': observed, 'expected_distance': expected,
            'floor': str(FLOOR),
            'meets_floor': score is not None and score >= FLOOR,
            'files': files}
