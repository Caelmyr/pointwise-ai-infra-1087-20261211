"""Open and verify a previously issued rate card when the accounts desk reconnects."""
from fractions import Fraction
import re

from ..ratings import code, digest, number, required, shelf
from .card import FLOOR, grade_rate

STAMP = re.compile(r'[a-f0-9]{64}\Z')


def preserved_card(image):
    expected = {'revision', 'stamp', 'start', 'end', 'kappa', 'rates', 'fee', 'fingerprint'}
    if not isinstance(image, dict) or image.keys() != expected:
        raise ValueError('invalid rate card contents')
    detail = {key: image[key] for key in expected if key != 'fingerprint'}
    code(detail['revision'], 'revision')
    first = number(detail['start'], 'first blind check day')
    number(detail['end'], 'last blind check day', first)
    if not isinstance(detail['stamp'], str) or not STAMP.fullmatch(detail['stamp']):
        raise ValueError('invalid audit stamp')
    raw = detail['kappa']
    if not isinstance(raw, str):
        raise ValueError('invalid card agreement')
    try:
        agreement = Fraction(raw)
    except (ValueError, ZeroDivisionError) as error:
        raise ValueError('invalid card agreement') from error
    if not FLOOR <= agreement <= 1 or str(agreement) != raw:
        raise ValueError('rate card does not meet agreement floor')
    grade_rate(detail['rates'])
    number(detail['fee'], 'handling fee', 1)
    if digest(detail) != image['fingerprint']:
        raise ValueError('rate card fingerprint mismatch')
    return image


def pack_cards(body):
    cards = {}
    for payload in shelf(required(body, 'cards'), 'rate cards'):
        card = preserved_card(payload)
        version = card['revision']
        if version in cards and cards[version] != card:
            raise ValueError(f'two incompatible rate cards for {version}')
        cards[version] = card
    catalog = [cards[revision] for revision in sorted(cards)]
    return {'cards': catalog, 'manifest': digest(catalog)}


def open_pack(body):
    catalog = pack_cards(body)
    if catalog['manifest'] != required(body, 'manifest'):
        raise ValueError('rate card mailer does not match its manifest')
    rev = code(required(body, 'revision'), 'requested revision')
    for card in catalog['cards']:
        if card['revision'] == rev:
            return {'revision': rev, 'card': card}
    return {'revision': rev, 'card': None}
