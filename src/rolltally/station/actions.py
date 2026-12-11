"""Operations for the intake and accounts terminals."""
from ..agreement import compare_terminals, estimate_pressure, incidents, rank_displacement, report, route_errors, terminal_quality
from ..archives import browse, check_store, close_register, compare_mailers, extract, inspect_mailer
from ..notices import compare_cards, exposure_by_lot, issue, open_pack, pack_cards, preserved_card, price_change, review_card_window
from ..payments import cash_exposure, compare_books, deposit_accounts, payout, proceeds_by_grade, verify_receipt
from ..ratings import Study, calendar_check, catalog, code, compare_intakes, number, required, trace_audits
from ..receiving import (STRATEGY, bill, bench_docket, can_file, compare_arrivals,
                        crane_check, crate_queue, inspection, parse_dispatch, plan_dispatch,
                        reopen_queue, reviewed_grade_totals, roll_owners, roll_status)


def activate(ledger, body):
    proposed = issue(body)
    if proposed['state'] == 'active':
        card = proposed['card']
        return dict(proposed, card=ledger.put('card', '', card['revision'], card))
    return proposed


def arrival(ledger, body):
    order = bill(body)
    ledger.read('card', '', order['revision'])
    return ledger.put('order', '', order['order'], order)


def check(ledger, body):
    evidence = inspection(body)
    order = ledger.read('order', '', evidence['order'])
    can_file(order, evidence, ledger.entries('check', order['order']))
    return ledger.put('check', order['order'], evidence['roll'], evidence)


def settle(ledger, body):
    # The normal automatic entry can also be reached through ``settle`` when the
    # request names no rolls: the dispatch policy decides the selection.  When
    # rolls are supplied explicitly this remains the low-level signed action,
    # now guarded against cross-slip double handover.
    if not isinstance(body, dict) or 'rolls' not in body:
        outcome = dispatch(ledger, body)
        if outcome['state'] in ('signed', 'confirmed'):
            return outcome['receipt']
        return outcome
    order = ledger.read('order', '', body['order'])
    standing = preserved_card(ledger.read('card', '', order['revision']))
    inspected = {value['roll']: value for value in ledger.entries('check', order['order'])}
    receipt = payout(standing, order, inspected, body)
    # A signed entity roll can never ride a second payment/loading voucher.
    # Retrying the very same slip is the only allowed reuse and is read back
    # through the immutable put below.
    owners = roll_owners(ledger.entries('payout', order['order']))
    for line in receipt['rolls']:
        prior = sorted(set(owners.get(line['roll'], ())) - {receipt['slip']})
        if prior:
            raise ValueError(f"roll {line['roll']} is already settled on slip {prior[0]}")
    return ledger.put('payout', order['order'], receipt['slip'], receipt)


def dispatch(ledger, body):
    """Normal receiving entry: file the note/evidence, then sign the next slip.

    The roll selection and split are decided by ``plan_dispatch`` (the chosen
    partial-delivery strategy); callers only supply the original order, the
    arrival evidence and the identity of the slip this request signs.  Retrying
    a signed request returns the original confirmed voucher without rewriting
    it.  Everything in this call shares one SQLite transaction, so a failure
    can never leave a half settlement behind.
    """
    request = parse_dispatch(body)
    order_id, slip = request['order'], request['slip']
    if request['note'] is not None:
        order = ledger.put('order', '', order_id, request['note'])
    else:
        order = ledger.read('order', '', order_id)

    existing_checks = ledger.entries('check', order_id)
    for evidence in request['checks']:
        if evidence['revision'] != order['revision']:
            raise ValueError('inspection is outside the arrival order')
        can_file(order, evidence, existing_checks)
        ledger.put('check', order_id, evidence['roll'], evidence)
        existing_checks.append(evidence)

    statements = ledger.entries('payout', order_id)
    confirmed = next((statement for statement in statements if statement['slip'] == slip), None)
    if confirmed is not None:
        receipt = verify_receipt(confirmed)
        return {'state': 'confirmed', 'strategy': STRATEGY, 'order': order_id, 'slip': slip,
                'retry': True, 'receipt': receipt,
                'floor': roll_status(order, ledger.entries('check', order_id), statements)}

    checks = {value['roll']: value for value in ledger.entries('check', order_id)}
    decision = plan_dispatch(order, list(checks.values()), statements, slip)
    floor = roll_status(order, ledger.entries('check', order_id), statements)
    if not decision['selected']:
        return {'state': 'waiting', 'strategy': STRATEGY, 'order': order_id, 'slip': slip,
                'selected': [], 'waiting': decision['waiting'],
                'already_settled': decision['already_settled'], 'floor': floor}

    standing = preserved_card(ledger.read('card', '', order['revision']))
    receipt = payout(standing, order, checks,
                     {'order': order_id, 'slip': slip, 'rolls': decision['selected']})
    ledger.put('payout', order_id, slip, receipt)
    statements = ledger.entries('payout', order_id)
    return {'state': 'signed', 'strategy': STRATEGY, 'order': order_id, 'slip': slip,
            'selected': decision['selected'], 'waiting': decision['waiting'],
            'already_settled': decision['already_settled'], 'receipt': receipt,
            'floor': roll_status(order, ledger.entries('check', order_id), statements)}


def read(ledger, body):
    stored = ledger.read('payout', code(required(body, 'order'), 'receiving order'),
                         code(required(body, 'slip'), 'settlement slip'))
    return verify_receipt(stored)


def totals(ledger, body):
    code(required(body, 'order'), 'receiving order')
    ledger.read('order', '', body['order'])
    statements = ledger.entries('payout', body['order'])
    return {'order': body['order'], 'statements': statements,
            'paid': sum(item['payout'] for item in statements), 'fees': sum(item['fee'] for item in statements)}


def current_order(ledger, body):
    key = code(required(body, 'order'), 'receiving order')
    return ledger.read('order', '', key)


def floor(ledger, body):
    order = current_order(ledger, body)
    return roll_status(order, ledger.entries('check', order['order']), ledger.entries('payout', order['order']))


def grades(ledger, body):
    order = current_order(ledger, body)
    return reviewed_grade_totals(order, ledger.entries('check', order['order']))


def shipment(ledger, body):
    return extract(ledger, code(required(body, 'order'), 'receiving order'))


def card(ledger, body):
    revision = code(required(body, 'revision'), 'rate revision')
    return preserved_card(ledger.read('card', '', revision))


def crane(ledger, body):
    order = current_order(ledger, body)
    return crane_check(order, floor(ledger, body), body)


def recheck(ledger, body):
    order = current_order(ledger, body)
    cutoff = number(required(body, 'older_than'), 'bench cutoff day')
    return reopen_queue(order, ledger.entries('check', order['order']), cutoff)


WRITES = {'activate': activate, 'arrival': arrival, 'inspect': check,
          'settle': settle, 'dispatch': dispatch, 'advance': dispatch}
READS = {'receipt': read, 'totals': totals, 'floor': floor, 'grades': grades, 'mailer': shipment,
         'receipts': browse, 'crane-check': crane, 'recheck': recheck, 'register-close': close_register, 'store-check': lambda ledger, _: check_store(ledger), 'card': card}
DIAGNOSTICS = {'audit': report, 'calendar': calendar_check, 'intake': lambda body: catalog(Study.load(body)),
               'intake-trace': trace_audits, 'intake-diff': compare_intakes,
               'terminals': terminal_quality, 'terminal-diff': compare_terminals, 'grade-errors': route_errors,
               'grade-incidents': incidents, 'card-pack': pack_cards, 'card-unpack': open_pack,
               'card-diff': compare_cards, 'price-impact': price_change, 'arrival-diff': compare_arrivals,
               'bench-docket': bench_docket, 'crate-queue': crate_queue, 'check-mailer': inspect_mailer,
               'reconcile-deposits': deposit_accounts, 'cash-exposure': cash_exposure, 'grade-proceeds': proceeds_by_grade,
               'grade-pressure': estimate_pressure, 'regrade-appeal': rank_displacement, 'price-lots': exposure_by_lot,
               'card-window': review_card_window, 'compare-books': compare_books, 'compare-mailers': compare_mailers}
COMMANDS = tuple(sorted(WRITES.keys() | READS.keys() | DIAGNOSTICS.keys()))


def run(ledger, verb, body):
    if not isinstance(body, dict):
        raise ValueError('operation payload must be an object')
    action = DIAGNOSTICS.get(verb)
    if action is not None:
        return action(body)
    action = WRITES.get(verb) or READS.get(verb)
    if action is None:
        raise ValueError('unknown station command')
    with ledger.open(modify=verb in WRITES) as journal:
        return action(journal, body)
