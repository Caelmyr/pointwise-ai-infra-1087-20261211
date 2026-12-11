"""List receipt runs by immutable keys and audit the store's database integrity."""
from ..payments import verify_receipt
from ..ratings import code, number, required


def browse(journal, body):
    order = code(required(body, 'order'), 'receiving order')
    journal.read('order', '', order)
    cursor = body.get('after')
    if cursor is not None:
        code(cursor, 'receipt cursor')
        journal.read('payout', order, cursor)
    limit = number(body.get('limit', 50), 'receipt page size', 1, 200)
    page = journal.page('payout', order, cursor or '', limit+1)
    records = [verify_receipt(row) for row in page[:limit]]
    return {'order': order, 'records': records, 'after': records[-1]['slip'] if len(page) > limit else None}


def check_store(journal):
    buckets = journal.count_buckets()
    integrity = journal.integrity()
    return {'buckets': {key: count for key, count in buckets}, 'integrity': integrity,
            'state': 'sound' if integrity == ['ok'] else 'damaged'}
