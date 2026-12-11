"""Bind a dispatchable pay scale to completed checks of an audit revision."""
from fractions import Fraction
import re

from ..ratings import code, digest, number, required, shelf

FLOOR = Fraction(3, 4)


def grade_rate(values):
    rates = shelf(values, 'three grade rates', 3)
    if len(rates) != 3 or any(type(value) is not int for value in rates):
        raise ValueError('expected three rates in cents')
    if rates != sorted(rates, reverse=True):
        raise ValueError('rate must not rise with damage')
    return [number(rate, 'cents') for rate in rates]


def issue(data):
    summary = required(data, 'audit')
    revision = code(required(summary, 'revision'), 'revision')
    rates = grade_rate(required(data, 'rates'))
    fee = number(required(data, 'fee'), 'handling fee', 1)
    token = required(summary, 'kappa')
    if token is not None and not isinstance(token, str):
        raise ValueError('invalid agreement fraction')
    try:
        kappa = Fraction(token) if token is not None else None
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError('invalid agreement fraction') from exc
    if kappa is None or kappa < FLOOR:
        return {'state': 'blocked', 'revision': revision, 'kappa': token}
    if kappa > 1:
        raise ValueError('agreement cannot exceed one')
    stamp = code(required(summary, 'stamp'), 'audit stamp')
    if re.fullmatch(r'[a-f0-9]{64}', stamp) is None:
        raise ValueError('invalid audit stamp')
    start = number(required(summary, 'start'), 'first day')
    end = number(required(summary, 'end'), 'last day', start)
    card = {'revision': revision, 'stamp': stamp, 'start': start, 'end': end,
            'kappa': str(kappa), 'rates': rates, 'fee': fee}
    return {'state': 'active', 'card': dict(card, fingerprint=digest(card))}
