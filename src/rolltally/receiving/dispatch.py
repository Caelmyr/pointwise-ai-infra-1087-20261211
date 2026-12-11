"""Normal receiving-desk entry: advance an order as independent reviews land.

The desk implements the *partial delivery with supplements* strategy chosen for
Rolltally: every dispatch request signs one settlement voucher for all rolls of
the original order that (1) already carry a qualified independent field review
and (2) have never appeared on a confirmed payout.  Reviewed rolls can therefore
be shipped and paid on the day their evidence arrives; any roll still waiting
for its next-day review stays in the yard and is picked up by a later
supplementary voucher.  Every actually signed slip carries exactly one handling
fee (the card's fixed fee).  The caller supplies the original receiving note
and the arrival evidence -- it never chooses the rolls, the slip split, or the
strategy.
"""
from ..ratings import code, required, shelf
from .dock import bill, inspection

STRATEGY = 'partial-delivery-supplement'


def parse_dispatch(body):
    """Validate one dispatch request and split it into note + evidence.

    The request carries the original receiving note fields (``order``,
    ``revision``, ``rolls``), the new identity of the slip this request signs
    (``slip``), and an optional batch of independent inspection slips under
    ``checks`` (alias ``evidence``/``inspections``).  A wrapped ``arrival``
    object is accepted as the note as well.
    """
    if not isinstance(body, dict):
        raise ValueError('dispatch payload must be an object')
    slip = code(required(body, 'slip'), 'settlement slip')
    wrapped = body.get('arrival')
    note_body = wrapped if isinstance(wrapped, dict) else body
    if 'rolls' in note_body:
        note = bill(note_body)
        order_id = note['order']
    else:
        order_id = code(required(body, 'order'), 'receiving order')
        note = None
    raw_checks = body.get('checks')
    if raw_checks is None:
        raw_checks = body.get('evidence', body.get('inspections', []))
    checks = [inspection(raw) for raw in shelf(raw_checks, 'dispatch evidence', 4096)]
    for evidence in checks:
        if evidence['order'] != order_id:
            raise ValueError('dispatch evidence belongs to a different receiving order')
    return {'order': order_id, 'slip': slip, 'note': note, 'checks': checks}


def roll_owners(statements):
    """Map every settled entity roll to the slips that already released it."""
    owners = {}
    for statement in statements:
        for line in statement['rolls']:
            owners.setdefault(line['roll'], []).append(statement['slip'])
    return {roll: sorted(slips) for roll, slips in owners.items()}


def plan_dispatch(order, checks, statements, slip):
    """Decide the single voucher this request should sign.

    Returns the deterministic, roll-sorted selection plus the audit trail of
    rolls already settled on earlier (possibly historic) vouchers and rolls
    still missing independent evidence.  Selection never repeats an entity
    roll, regardless of how the original note is re-uploaded or what supplement
    number the caller puts on the request.
    """
    reviewed = {evidence['roll']: evidence for evidence in checks}
    owners = roll_owners(statements)
    selected = sorted(roll for roll in order['rolls']
                      if roll in reviewed and roll not in owners)
    waiting = sorted(roll for roll in order['rolls'] if roll not in reviewed)
    already_settled = sorted(roll for roll in order['rolls'] if roll in owners)
    return {'strategy': STRATEGY, 'slip': slip, 'selected': selected,
            'waiting': waiting, 'already_settled': already_settled,
            'owners': owners}
