"""Compare cashier deposits and approved transfer documents for close of business."""
from ..ratings import code, number, required, shelf
from .proofs import statement_totals


def deposit_accounts(body):
    authorized = statement_totals(required(body, 'receipts'))
    incoming = {}
    for raw in shelf(required(body, 'deposits'), 'bank deposits', 4096):
        remittance = code(required(raw, 'transfer'), 'bank transfer identity')
        match = (code(required(raw, 'order'), 'receiving order'), code(required(raw, 'slip'), 'settlement slip'))
        cents = number(required(raw, 'cents'), 'transferred cents', maximum=10**18)
        if incoming.setdefault(remittance, (match, cents)) != (match, cents):
            raise ValueError('bank transfer has different reported values')
    observed = {}
    for match, cents in incoming.values():
        observed[match] = observed.get(match, 0) + cents
    planned = {(slip['order'], slip['slip']): slip['payout'] for slip in authorized['slips']}
    findings = []
    for order, slip in sorted(observed.keys() | planned.keys()):
        key = order, slip
        received, owed = observed.get(key), planned.get(key)
        if received == owed:
            continue
        if owed is None:
            reason = 'unknown-slip'
        elif received is None:
            reason = 'outstanding'
        else:
            reason = 'amount-differs'
        findings.append({'order': order, 'slip': slip, 'expected': owed, 'received': received, 'reason': reason})
    return {'reconciled': not findings and not authorized['duplicate_rolls'], 'unmatched': findings,
            'duplicate_rolls': authorized['duplicate_rolls'], 'received': sum(observed.values())}


def cash_exposure(body):
    signed = statement_totals(required(body, 'receipts'))
    upper = number(required(body, 'limit'), 'authorized payout ceiling', maximum=10**18)
    return {'gross': signed['gross'], 'fee': signed['fees'], 'payout': signed['payout'],
            'available': max(upper - signed['payout'], 0), 'over': max(signed['payout'] - upper, 0)}


def proceeds_by_grade(body):
    """Group the paid ledger for purchasing reports while preserving exceptions."""
    from ..ratings import GRADES

    source = statement_totals(required(body, 'receipts'))
    bands = {grade: {'units': 0, 'cents': 0, 'orders': set()} for grade in GRADES}
    for proof in source['slips']:
        for roll in proof['rolls']:
            current = bands[roll['grade']]
            current['units'] += roll['mass']
            current['cents'] += roll['cents']
            current['orders'].add(proof['order'])
    return {'grades': [{'grade': grade, 'units': value['units'], 'cents': value['cents'],
                        'order_count': len(value['orders'])} for grade, value in bands.items()],
            'net': source['payout'], 'handling': source['fees'], 'duplicate_rolls': source['duplicate_rolls']}


def compare_books(body):
    """Identify transfers present only on one side of an accounts export."""
    left = statement_totals(required(body, 'posted'))
    right = statement_totals(required(body, 'received'))
    a = {(proof['order'], proof['slip']): proof for proof in left['slips']}
    b = {(proof['order'], proof['slip']): proof for proof in right['slips']}
    mismatch = []
    for order, slip in sorted(a.keys() | b.keys()):
        first, second = a.get((order, slip)), b.get((order, slip))
        before, after = (first['fingerprint'] if first else None), (second['fingerprint'] if second else None)
        if before != after:
            mismatch.append({'order': order, 'slip': slip, 'posted': before, 'received': after})
    return {'changes': mismatch, 'posted_total': left['payout'], 'received_total': right['payout']}
