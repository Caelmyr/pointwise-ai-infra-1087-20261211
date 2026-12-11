"""Trace audit receipts without confusing review weight with the number of rolls."""
from .intake import Study
from .records import code, required, shelf


def disposition(study, row):
    if row.state in ('padding', 'practice'):
        return row.state
    if row.revision != study.revision:
        return 'other-revision'
    if row.day < study.start:
        return 'before-window'
    if row.day > study.end:
        return 'after-window'
    return 'accepted'


def catalog(study):
    counts = {}
    file_receipts = []
    for key, rows in study.files:
        kept = 0
        for row in rows:
            state = disposition(study, row)
            counts[state] = counts.get(state, 0) + 1
            if state == 'accepted':
                kept += 1
        file_receipts.append({'key': key, 'distinct_rows': len(rows), 'used': kept})
    return {'revision': study.revision, 'window': [study.start, study.end], 'disposition': counts,
            'retransmitted': study.repeat, 'files': file_receipts, 'stamp': study.stamp()}


def trace_audits(body):
    study = Study.load(required(body, 'study'))
    requested = [code(reference, 'audit identity') for reference in shelf(required(body, 'uids'), 'audit queries')]
    known = {row.uid: (key, row) for key, rows in study.files for row in rows}
    traced = []
    for uid in requested:
        entry = known.get(uid)
        if entry is None:
            traced.append({'uid': uid, 'state': 'absent'})
        else:
            key, row = entry
            traced.append({'uid': uid, 'state': disposition(study, row), 'receipt_file': key, 'record': row.wire()})
    return {'traces': traced, 'stamp': study.stamp()}


def compare_intakes(body):
    initial = Study.load(required(body, 'initial'))
    refresh = Study.load(required(body, 'refresh'))
    before = {row.uid: row for row in initial.roster()}
    after = {row.uid: row for row in refresh.roster()}
    common = before.keys() & after.keys()
    altered = []
    for uid in sorted(common):
        old, new = before[uid], after[uid]
        if old != new:
            differences = [field for field, value in old.wire().items() if new.wire()[field] != value]
            altered.append({'uid': uid, 'fields': differences})
    return {'added': sorted(after.keys() - before.keys()), 'removed': sorted(before.keys() - after.keys()),
            'altered': altered, 'prior_stamp': initial.stamp(), 'current_stamp': refresh.stamp()}
