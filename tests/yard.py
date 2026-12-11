"""Receipts and independent paper-grade inspections for a small loading bay."""
from pathlib import Path
from tempfile import TemporaryDirectory

from rolltally.archives import Ledger
from rolltally.payments import payout
from rolltally.receiving import bill
from rolltally.station import run


def blind(identity, truth=0, guess=0, **changes):
    return dict({'uid': identity, 'reference': truth, 'predicted': guess, 'weight': 1,
                 'revision': 'yard-2', 'day': 7, 'station': 'ramp-c', 'state': 'blind'}, **changes)


def study(*rows, **changes):
    defaults = {'revision': 'yard-2', 'start': 4, 'end': 9,
                'packets': [{'key': 'original-file', 'rows': list(rows)}]}
    return dict(defaults, **changes)


def ordinary(rows=None):
    if rows is None:
        rows = [blind('low', 0, 0, weight=2), blind('mid', 1, 1, weight=4),
                blind('high', 2, 2, weight=3), blind('mild', 0, 1)]
    return study(*rows)


def card_body(report, fee=90, rates=(4350, 3010, 1725)):
    return {'audit': report, 'rates': list(rates), 'fee': fee}


def incoming(order='freight-3', revision='yard-2'):
    return {'order': order, 'revision': revision,
            'rolls': [{'roll': 'known-1', 'mass': 2}, {'roll': 'late-2', 'mass': 3}]}


def evidence(roll='known-1', grade=1, order='freight-3', revision='yard-2', day=12):
    return {'order': order, 'revision': revision, 'roll': roll, 'independent': f'measure-{roll}',
            'grade': grade, 'day': day}


def settlement(*rolls, slip='first-slip', order='freight-3'):
    return {'order': order, 'slip': slip, 'rolls': list(rolls)}


def accounts(case):
    root = Path(case.enterContext(TemporaryDirectory()))
    return Ledger(root / 'bay.sqlite')


def ready(ledger, **options):
    check = run(ledger, 'audit', ordinary())
    accepted = run(ledger, 'activate', card_body(check))
    run(ledger, 'arrival', incoming(**options))
    run(ledger, 'inspect', evidence(**options))
    return accepted['card']


def archived_duplicate(ledger, card, slip='old-cashbook-page'):
    """Import a closed historic statement that predates per-roll release protection."""
    arrived = bill(incoming())
    prior = payout(card, arrived, {'known-1': evidence()}, settlement('known-1', slip=slip))
    with ledger.open(modify=True) as journal:
        journal.put('payout', 'freight-3', slip, prior)
    return prior
