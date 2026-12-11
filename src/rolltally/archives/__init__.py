"""Persistent dispatch and accounting evidence."""
from .mailer import close_register, compare_mailers
from .mailer import extract, inspect_mailer
from .paging import browse, check_store
from .storage import Clash, Ledger, Missing

__all__ = (
    'Clash', 'Ledger', 'Missing', 'browse',
    'check_store', 'close_register', 'compare_mailers', 'extract',
    'inspect_mailer',
)
