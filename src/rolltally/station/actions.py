"""Operations for the intake and accounts terminals."""
from ..agreement import compare_terminals, estimate_pressure, incidents, rank_displacement, report, route_errors, terminal_quality
from ..archives import browse, check_store, close_register, compare_mailers, extract, inspect_mailer
from ..notices import compare_cards, exposure_by_lot, issue, open_pack, pack_cards, preserved_card, price_change, review_card_window
from ..payments import cash_exposure, compare_books, deposit_accounts, payout, proceeds_by_grade, verify_receipt
from ..ratings import Study, calendar_check, catalog, code, compare_intakes, number, required, trace_audits
from ..receiving import bill, bench_docket, can_file, compare_arrivals, crane_check, crate_queue, inspection, reopen_queue, reviewed_grade_totals, roll_status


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
    order = ledger.read('order', '', body['order'])
    standing = preserved_card(ledger.read('card', '', order['revision']))
    inspected = {value['roll']: value for value in ledger.entries('check', order['order'])}
    receipt = payout(standing, order, inspected, body)
    return ledger.put('payout', order['order'], receipt['slip'], receipt)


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


WRITES = {'activate': activate, 'arrival': arrival, 'inspect': check, 'settle': settle}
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
