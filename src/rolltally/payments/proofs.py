"""Check account statements from independently transported receipt copies."""
import re

from ..ratings import code, digest, number, required, shelf


def verify_receipt(receipt):
    fields = {'order', 'slip', 'revision', 'card', 'rolls', 'gross', 'fee', 'payout', 'fingerprint'}
    if not isinstance(receipt, dict) or receipt.keys() != fields:
        raise ValueError('invalid statement fields')
    identity = code(required(receipt, 'slip'), 'settlement slip')
    code(required(receipt, 'order'), 'receiving order')
    code(required(receipt, 'revision'), 'rate revision')
    fingerprint = required(receipt, 'card')
    if not isinstance(fingerprint, str) or not re.fullmatch('[0-9a-f]{64}', fingerprint):
        raise ValueError('invalid rate card fingerprint')
    entries = shelf(required(receipt, 'rolls'), 'settled rolls')
    if not entries:
        raise ValueError('settlement has no paper rolls')
    visited = set()
    gross = 0
    for line in entries:
        if not isinstance(line, dict) or line.keys() != {'roll', 'check', 'grade', 'mass', 'cents'}:
            raise ValueError('invalid settlement roll fields')
        roll = code(required(line, 'roll'), 'roll identity')
        if roll in visited:
            raise ValueError('receipt names one roll twice')
        visited.add(roll)
        code(required(line, 'check'), 'independent evidence')
        number(required(line, 'grade'), 'grade', 0, 2)
        number(required(line, 'mass'), 'roll mass', 1, 10**6)
        gross += number(required(line, 'cents'), 'extended cents', maximum=10**15)
    fee = number(required(receipt, 'fee'), 'handling cents', 1)
    submitted = number(required(receipt, 'gross'), 'gross cents', maximum=10**18)
    net = number(required(receipt, 'payout'), 'payout cents', maximum=10**18)
    if gross != submitted or gross - fee != net or gross < fee:
        raise ValueError('gross, fee and payout do not reconcile')
    contract = {key: value for key, value in receipt.items() if key != 'fingerprint'}
    if digest(contract) != required(receipt, 'fingerprint'):
        raise ValueError(f'receipt fingerprint mismatch for {identity}')
    return receipt


def statement_totals(receipts):
    accepted = {}
    for raw in shelf(receipts, 'account statements', 4096):
        proof = verify_receipt(raw)
        key = (proof['order'], proof['slip'])
        if accepted.setdefault(key, proof) != proof:
            raise ValueError('settlement copies disagree')
    by_roll = {}
    for receipt in accepted.values():
        for line in receipt['rolls']:
            key = (receipt['order'], line['roll'])
            by_roll.setdefault(key, []).append(receipt['slip'])
    duplicate = [{'order': order, 'roll': roll, 'slips': sorted(names)}
                 for (order, roll), names in sorted(by_roll.items()) if len(names) > 1]
    totals = [accepted[key] for key in sorted(accepted)]
    return {'slips': totals, 'gross': sum(proof['gross'] for proof in totals),
            'fees': sum(proof['fee'] for proof in totals), 'payout': sum(proof['payout'] for proof in totals),
            'duplicate_rolls': duplicate}
