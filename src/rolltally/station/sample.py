"""Exercise all desks on an ordinary shipment, then measure blind file handling."""
from random import Random
from statistics import median, quantiles
from time import perf_counter
import tracemalloc

from ..ratings import number
from .actions import run


def blind(index, seed=0):
    reference = (index + seed) % 3
    predicted = (reference + 1) % 3 if index % 19 == 5 else reference
    return {'uid': f'bench-{index}', 'station': f'yard-{index % 5}', 'revision': 'april-3', 'day': 22,
            'reference': reference, 'predicted': predicted, 'weight': index%7+1, 'state': 'blind'}


def intake(records, width):
    files = [{'key': f'audit-{offset}', 'rows': records[offset:offset+width]}
             for offset in range(0, len(records), width)]
    return {'revision': 'april-3', 'start': 20, 'end': 24, 'packets': files}


def demo(ledger):
    study = run(ledger, 'audit', intake([blind(index) for index in range(23)], 8))
    authorization = run(ledger, 'activate', {'audit': study, 'rates': [4200, 3100, 1900], 'fee': 260})
    order = {'order': 'flat-cart', 'revision': 'april-3'}
    run(ledger, 'arrival', dict(order, rolls=[{'roll': 'north-8', 'mass': 3}, {'roll': 'south-10', 'mass': 2}]))
    for index, roll in enumerate(('north-8', 'south-10'), 1):
        run(ledger, 'inspect', dict(order, roll=roll, independent=f'measure-{index}', grade=index, day=25))
    receipt = run(ledger, 'settle', dict(order, slip='morning-cart', rolls=['north-8', 'south-10']))
    mailer = run(ledger, 'mailer', order)
    return {'activation': authorization, 'receipt': receipt, 'floor': run(ledger, 'floor', order),
            'verified': run(ledger, 'check-mailer', mailer)}


def bench(ledger, rows, repeat):
    rows = number(rows, 'benchmark rows', 1, 47*96)
    repeat = number(repeat, 'benchmark repeats', 1, 30)
    study = intake([blind(index) for index in range(rows)], 47)
    runs = []
    tracemalloc.start()
    try:
        for _ in range(repeat):
            tick = perf_counter()
            last = run(ledger, 'audit', study)
            runs.append(perf_counter()-tick)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    upper = quantiles(runs, n=20, method='inclusive')[-1] if len(runs) > 1 else runs[0]
    return {'records': rows, 'packets': len(study['packets']), 'repeat': repeat, 'used_weight': last['weight'],
            'median_ms': median(runs)*1000, 'p95_ms': upper*1000, 'peak_bytes': peak}


def fuzz(ledger, rounds, seed):
    rounds = number(rounds, 'replay rounds', 1, 256)
    rng = Random(number(seed, 'replay seed', 0, 2**32-1))
    unchanged = conflict = 0
    for _ in range(rounds):
        pool = [blind(index, rng.randrange(9)) for index in range(rng.randrange(5, 40))]
        initial = run(ledger, 'intake', intake(pool, 43))['stamp']
        rng.shuffle(pool)
        arrived = intake(pool+[pool[0]], rng.randrange(2, 11))
        rng.shuffle(arrived['packets'])
        if initial == run(ledger, 'intake', arrived)['stamp']:
            unchanged += 1
        duplicate = dict(pool[0], weight=pool[0]['weight']+1)
        arrived['packets'].append({'key': 'differing-retry', 'rows': [duplicate]})
        try:
            run(ledger, 'intake', arrived)
        except ValueError:
            conflict += 1
    return {'rounds': rounds, 'seed': seed, 'same_receipts': unchanged, 'conflicts_found': conflict}
