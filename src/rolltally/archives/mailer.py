"""Export one receiving order as a checkable audit envelope."""
from ..notices import preserved_card
from ..payments import statement_totals
from ..ratings import code, digest, number, required, shelf
from ..receiving import inspection


def extract(journal, order_id):
    order = journal.read('order', '', order_id)
    card = preserved_card(journal.read('card', '', order['revision']))
    checks = journal.entries('check', order_id)
    issued = statement_totals(journal.entries('payout', order_id))
    payload = {'arrival': order, 'card': card, 'checks': checks, 'payouts': issued['slips']}
    return dict(payload, manifest=digest(payload))


def inspect_mailer(body):
    snapshot = {key: required(body, key) for key in ('arrival', 'card', 'checks', 'payouts')}
    if digest(snapshot) != required(body, 'manifest'):
        raise ValueError('mail copy differs from sealed order manifest')
    attempt = snapshot['arrival']
    order_id = code(required(attempt, 'order'), 'receiving order')
    revision = code(required(attempt, 'revision'), 'rate revision')
    card = preserved_card(snapshot['card'])
    if card['revision'] != revision:
        raise ValueError('order rate version differs from enclosed card')
    units = required(attempt, 'rolls')
    if not isinstance(units, dict) or not units:
        raise ValueError('order contains no usable roll manifest')
    for identifier, mass in units.items():
        code(identifier, 'roll identity')
        number(mass, 'roll mass', 1, 10**6)
    checks = {}
    for raw in shelf(snapshot['checks'], 'filed physical checks'):
        evidence = inspection(raw)
        source = evidence['roll']
        if required(evidence, 'order') != order_id or required(evidence, 'revision') != revision:
            raise ValueError('mail contains a foreign inspection')
        if source not in required(attempt, 'rolls') or source in checks:
            raise ValueError('inspection does not identify an unambiguous roll')
        checks[source] = evidence
    totals = statement_totals(snapshot['payouts'])
    for slip in totals['slips']:
        if slip['card'] != card['fingerprint'] or slip['order'] != order_id or slip['revision'] != revision:
            raise ValueError('statement is attached to a different rate card or order')
        for line in slip['rolls']:
            present = checks.get(line['roll'])
            if not present or present['independent'] != line['check'] or present['grade'] != line['grade']:
                raise ValueError('statement has no corresponding bench inspection')
            if attempt['rolls'][line['roll']] != line['mass'] or card['rates'][line['grade']]*line['mass'] != line['cents']:
                raise ValueError('statement mass or grade rate disagrees with evidence')
    return {'order': order_id, 'revision': revision, 'issued': len(totals['slips']),
            'checked': len(checks), 'duplicate_rolls': totals['duplicate_rolls'], 'payout': totals['payout']}


def compare_mailers(body):
    """Track receipts added or changed between dispatch and accounting copies."""
    earlier, later = required(body, 'earlier'), required(body, 'later')
    older, newer = inspect_mailer(earlier), inspect_mailer(later)
    if older['order'] != newer['order']:
        raise ValueError('mailers describe different orders')
    old_receipts = {row['slip']: row['fingerprint'] for row in earlier['payouts']}
    new_receipts = {row['slip']: row['fingerprint'] for row in later['payouts']}
    matched = old_receipts.keys() & new_receipts.keys()
    return {'order': older['order'], 'added': sorted(new_receipts.keys() - old_receipts.keys()),
            'dropped': sorted(old_receipts.keys() - new_receipts.keys()),
            'replaced': sorted(name for name in matched if old_receipts[name] != new_receipts[name]),
            'paid_delta': newer['payout'] - older['payout'], 'revision_matches': older['revision'] == newer['revision']}


def close_register(journal, body):
    ids = [code(raw, 'receiving order') for raw in shelf(required(body, 'orders'), 'closing orders')]
    confirmed = []
    for identity in sorted(set(ids)):
        snapshot = extract(journal, identity)
        summary = inspect_mailer(snapshot)
        confirmed.append({'order': identity, 'manifest': snapshot['manifest'], 'payout': summary['payout'],
                          'multiple_uses': summary['duplicate_rolls']})
    return {'orders': confirmed, 'payout': sum(row['payout'] for row in confirmed),
            'requires_review': any(row['multiple_uses'] for row in confirmed)}
