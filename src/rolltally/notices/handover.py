"""Record what changed when the buying manager distributes a newer rate scale."""
from ..ratings import GRADES, number, required
from .envelope import preserved_card


def compare_cards(body):
    previous = preserved_card(required(body, 'previous'))
    current = preserved_card(required(body, 'current'))
    return {'previous': previous['revision'], 'current': current['revision'],
            'rates_delta': [now - old for old, now in zip(previous['rates'], current['rates'], strict=True)],
            'fee_delta': current['fee'] - previous['fee'], 'same_evidence': previous['stamp'] == current['stamp'],
            'windows_overlap': max(current['start'], previous['start']) <= min(current['end'], previous['end'])}


def price_change(body):
    previous = preserved_card(required(body, 'previous'))
    current = preserved_card(required(body, 'current'))
    weights = required(body, 'grade_units')
    if not isinstance(weights, list) or len(weights) != len(GRADES):
        raise ValueError('billable units require one bucket per grade')
    values = [number(raw, 'grade units') for raw in weights]
    pieces = [{'grade': grade, 'units': values[grade],
               'previous': previous['rates'][grade]*values[grade], 'current': current['rates'][grade]*values[grade]}
              for grade in GRADES]
    old = sum(row['previous'] for row in pieces)
    new = sum(row['current'] for row in pieces)
    return {'bands': pieces, 'handling_before': previous['fee'], 'handling_after': current['fee'],
            'gross_delta': new - old, 'for_one_transfer': (new-current['fee'])-(old-previous['fee'])}


def exposure_by_lot(body):
    """Compare candidate rate cards against the known grade mix of pending lots."""
    from ..ratings import code, shelf

    programs = [preserved_card(required(body, 'previous')), preserved_card(required(body, 'current'))]
    groups = shelf(required(body, 'lots'), 'purchase lots', 1024)
    exposure = {}
    for group in groups:
        identifier = code(required(group, 'lot'), 'lot identity')
        buckets = shelf(required(group, 'grade_units'), 'grade units', 3)
        if len(buckets) != len(GRADES):
            raise ValueError('recorded load has no full grade mix')
        samples = tuple(number(raw, 'grade units') for raw in buckets)
        if exposure.setdefault(identifier, samples) != samples:
            raise ValueError('pending lot grade weights disagree')
    results = []
    for identifier, samples in sorted(exposure.items()):
        gross = [sum(rate*units for rate, units in zip(card['rates'], samples, strict=True)) for card in programs]
        release = [value-card['fee'] if value >= card['fee'] else None for value, card in zip(gross, programs, strict=True)]
        results.append({'lot': identifier, 'total_units': sum(samples), 'gross': gross, 'release_net': release})
    return {'revisions': [card['revision'] for card in programs], 'lots': results}


def review_card_window(body):
    card = preserved_card(required(body, 'card'))
    day = number(required(body, 'day'), 'arrival day')
    if day < card['start']:
        state, distance = 'before', card['start'] - day
    elif day > card['end']:
        state, distance = 'after', day - card['end']
    else:
        state, distance = 'within', 0
    return {'revision': card['revision'], 'calibration_window': state, 'day_gap': distance}
