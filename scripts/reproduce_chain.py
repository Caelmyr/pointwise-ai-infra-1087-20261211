#!/usr/bin/env python3
"""Rolltally 本机端到端复跑：加权抽审校准 -> 核准发卡 -> 收货自动 dispatch -> 签出结款。

复跑两幕（对应任务要求）：

  第一幕：同一份九格加权盲审（全局二次加权 Cohen κ 恰好 = 3/4）分别以
          * 整包（一个 packet）
          * 不均匀拆片（1+2+1 条核心记录拆成三个大小不一的 packet，并混入
            练习/填充/越窗/异版本记录；另有乱序重发形态做额外核对）
          进站，各自激活同版本卡，再用同一个「部分出货 + 次日补单」流程
          推进三卷订单：先签已复核的两卷（第一张单、一次搬运费），
          末卷复核后补开第二张单（再扣一次费），并重试首张请求。
          两个形态的核准结论、卡片指纹、两次凭证指纹和纸卷去向必须完全相同。

  第二幕：固定一张已核准卡和一张历史已结凭证（旧账直接入账，绕过新保护），
          补入第二卷的独立复核，然后用「新的补单身份」提交包含两卷的原收货单。
          dispatch 只能为未结的第二卷签一张新补单；读回两张实际结款凭证与
          纸卷去向，证明同一原订单下已结算实体卷没有重复交接，费用逐单扣取。

只使用 Python 3.11 标准库与本仓库 src 下的 rolltally。可直接：

    python3 scripts/reproduce_chain.py

也可用隔离模式运行（脚本自行把 src 加入 sys.path）：

    python3 -I scripts/reproduce_chain.py

退出码 0 表示全部断言通过；否则为 1。证据 JSON 写入 var/repro/。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from random import Random

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from rolltally.archives import Ledger, inspect_mailer  # noqa: E402
from rolltally.payments import payout, statement_totals  # noqa: E402
from rolltally.ratings import digest  # noqa: E402
from rolltally.receiving import bill, inspection  # noqa: E402
from rolltally.station import run  # noqa: E402

RUN_DIR = ROOT / 'var' / 'repro'

FAILURES: list[str] = []
CHECKS = 0


def check(condition: bool, label: str, detail=None) -> None:
    global CHECKS
    CHECKS += 1
    if condition:
        print(f'  PASS  {label}')
    else:
        FAILURES.append(label)
        print(f'  FAIL  {label}' + (f' -> {detail!r}' if detail is not None else ''))


def info(label: str, value) -> None:
    print(f'        {label}: {value}')


# ---------------------------------------------------------------------------
# 同一份加权抽审：九格权重矩阵 [[3,0,0],[0,2,0],[0,4,3]] 的全局 κ 恰为 3/4
# ---------------------------------------------------------------------------

def core_rows(revision: str) -> list[dict]:
    return [
        {'uid': 'pair-00', 'station': 'north', 'revision': revision, 'day': 22,
         'weight': 3, 'reference': 0, 'predicted': 0, 'state': 'blind'},
        {'uid': 'pair-11', 'station': 'north', 'revision': revision, 'day': 23,
         'weight': 2, 'reference': 1, 'predicted': 1, 'state': 'blind'},
        {'uid': 'pair-21', 'station': 'south', 'revision': revision, 'day': 24,
         'weight': 4, 'reference': 2, 'predicted': 1, 'state': 'blind'},
        {'uid': 'pair-22', 'station': 'south', 'revision': revision, 'day': 25,
         'weight': 3, 'reference': 2, 'predicted': 2, 'state': 'blind'},
    ]


def contamination_rows(revision: str) -> list[dict]:
    return [
        {'uid': 'fill-padding', 'station': 'south', 'revision': revision, 'day': 22,
         'weight': 0, 'reference': None, 'predicted': None, 'state': 'padding'},
        {'uid': 'train-practice', 'station': 'north', 'revision': revision, 'day': 22,
         'weight': 900, 'reference': 2, 'predicted': 0, 'state': 'practice'},
        {'uid': 'before-window', 'station': 'north', 'revision': revision, 'day': 19,
         'weight': 200, 'reference': 2, 'predicted': 0, 'state': 'blind'},
        {'uid': 'after-window', 'station': 'south', 'revision': revision, 'day': 29,
         'weight': 200, 'reference': 2, 'predicted': 0, 'state': 'blind'},
        {'uid': 'other-revision', 'station': 'north', 'revision': 'old-card', 'day': 22,
         'weight': 200, 'reference': 0, 'predicted': 2, 'state': 'blind'},
    ]


def audit_body(revision: str, shape: str) -> dict:
    core, junk = core_rows(revision), contamination_rows(revision)
    base = {'revision': revision, 'start': 20, 'end': 28}
    if shape == 'whole':
        packets = [{'key': 'whole-package', 'rows': core + junk}]
    elif shape == 'split':
        # 不均匀拆片：核心记录按 1 / 2 / 1 分到三个大小不同的文件，杂质随片散落。
        packets = [
            {'key': 'slice-a', 'rows': [core[0], junk[0]]},
            {'key': 'slice-b', 'rows': [core[1], core[2], junk[1]]},
            {'key': 'slice-c', 'rows': [core[3], *junk[2:]]},
        ]
    elif shape == 'shuffled-resend':
        rng = Random(1087)
        packets = [
            {'key': 'slice-a', 'rows': [core[0], junk[0]]},
            {'key': 'slice-b', 'rows': [core[1], core[2], junk[1]]},
            {'key': 'slice-c', 'rows': [core[3], *junk[2:]]},
        ]
        rng.shuffle(packets)
        for packet in packets:
            rng.shuffle(packet['rows'])
        # 同身份、同规范内容的重发只算一次。
        packets[-1]['rows'].append(dict(core[0]))
    else:
        raise ValueError(shape)
    return dict(base, packets=packets)


def evidence(order: str, roll: str, grade: int, independent: str,
             revision: str, day: int = 30) -> dict:
    return {'order': order, 'roll': roll, 'revision': revision,
            'independent': independent, 'grade': grade, 'day': day}


def read_floor_map(ledger: Ledger, order_id: str) -> dict:
    floor = run(ledger, 'floor', {'order': order_id})
    return {row['roll']: {'state': row['state'], 'slips': row['slips'],
                          'grade': row['grade'], 'units': row['units']}
            for row in floor['rolls']}


# ---------------------------------------------------------------------------
# 第一幕：整包 vs 不均匀拆片，各自走完核准 -> 两波 dispatch -> 实际签出
# ---------------------------------------------------------------------------

PHASE_A_ORDER = 'phase-a-cart'
PHASE_A_REV = 'chain-exact-34'
PHASE_A_NOTE = {
    'order': PHASE_A_ORDER, 'revision': PHASE_A_REV,
    'rolls': [{'roll': 'a-zero', 'mass': 2},
              {'roll': 'a-one', 'mass': 3},
              {'roll': 'a-two', 'mass': 1}],
}
A_EV = {
    'a-zero': evidence(PHASE_A_ORDER, 'a-zero', 0, 'ind-a-zero', PHASE_A_REV),
    'a-one': evidence(PHASE_A_ORDER, 'a-one', 1, 'ind-a-one', PHASE_A_REV),
    'a-two': evidence(PHASE_A_ORDER, 'a-two', 2, 'ind-a-two', PHASE_A_REV, day=31),
}


def drive_phase_a(shape: str) -> dict:
    print(f'\n=== 第一幕 / 形态 {shape} ===')
    db_path = RUN_DIR / f'phase-a-{shape}.sqlite'
    db_path.unlink(missing_ok=True)
    ledger = Ledger(db_path)

    audited = run(ledger, 'audit', audit_body(PHASE_A_REV, shape))
    print('  全局九格权重矩阵:', audited['cells'])
    info('kappa', audited['kappa'])
    info('实测档差 O', audited['observed_distance'])
    info('随机期望档差 E', audited['expected_distance'])
    info('纳入支持权重', audited['weight'])
    check(audited['kappa'] == '3/4', f'[{shape}] 全局 κ 精确等于 3/4（恰好达标可发卡）', audited['kappa'])
    check(audited['meets_floor'] is True, f'[{shape}] 报告核准标记为 True')
    check(audited['weight'] == 12, f'[{shape}] 仅四条 blind 核心权重 3+2+4+3=12 入评', audited['weight'])
    check(audited['cells'] == [[3, 0, 0], [0, 2, 0], [0, 4, 3]],
          f'[{shape}] 九格配对权重与手工汇总一致', audited['cells'])

    activated = run(ledger, 'activate',
                    {'audit': audited, 'rates': [4200, 3100, 1900], 'fee': 260})
    check(activated['state'] == 'active', f'[{shape}] 3/4 核准线 exact compare 后发卡', activated.get('state'))
    card = activated['card']
    check(card['kappa'] == '3/4' and card['fingerprint'] == digest(
        {k: v for k, v in card.items() if k != 'fingerprint'}),
        f'[{shape}] 卡片自指纹闭合', card['fingerprint'])

    # 第一波：只有 a-zero / a-one 取得独立复核 -> 程序自动签第一张单。
    wave1_body = dict(PHASE_A_NOTE, slip='wave-1', checks=[A_EV['a-zero'], A_EV['a-one']])
    first = run(ledger, 'dispatch', wave1_body)
    check(first['state'] == 'signed', f'[{shape}] 第一波 dispatch 签出', first['state'])
    check(first['selected'] == ['a-one', 'a-zero'],
          f'[{shape}] 程序自行选出已复核且未结的两卷（调用方未选卷）', first['selected'])
    check(first['waiting'] == ['a-two'], f'[{shape}] 末卷留在未交清单', first['waiting'])
    r1 = first['receipt']
    check((r1['gross'], r1['fee'], r1['payout']) == (17700, 260, 17440),
          f'[{shape}] 第一张单金额=固定重量×当时等级，扣一次搬运费',
          (r1['gross'], r1['fee'], r1['payout']))
    check([(line['roll'], line['grade'], line['mass'], line['cents']) for line in r1['rolls']]
          == [('a-one', 1, 3, 9300), ('a-zero', 0, 2, 8400)],
          f'[{shape}] 第一单结款行使用原单计费重量与独立现场等级', r1['rolls'])

    # 同一结款请求重试：只能读回原已确认凭证。
    retry = run(ledger, 'dispatch', wave1_body)
    check(retry['state'] == 'confirmed' and retry['retry'] is True,
          f'[{shape}] 重试识别为原请求读回', retry['state'])
    check(retry['receipt']['fingerprint'] == r1['fingerprint'],
          f'[{shape}] 重试返回原凭证指纹，不重签', retry['receipt']['fingerprint'])

    # 第二波：末卷次日复核到位，整单证据随原收货单一并补传 -> 补开第二张单。
    wave2_body = dict(PHASE_A_NOTE, slip='wave-2',
                      checks=[A_EV['a-zero'], A_EV['a-one'], A_EV['a-two']])
    second = run(ledger, 'dispatch', wave2_body)
    check(second['state'] == 'signed', f'[{shape}] 第二波补单签出', second['state'])
    check(second['selected'] == ['a-two'],
          f'[{shape}] 补单只含新复核的末卷，已释放卷不重复', second['selected'])
    r2 = second['receipt']
    check((r2['gross'], r2['fee'], r2['payout']) == (1900, 260, 1640),
          f'[{shape}] 第二张补单独立扣一次搬运费', (r2['gross'], r2['fee'], r2['payout']))
    check(r2['card'] == card['fingerprint'], f'[{shape}] 补单沿用同一核准卡指纹')

    totals = run(ledger, 'totals', {'order': PHASE_A_ORDER})
    check(len(totals['statements']) == 2 and totals['paid'] == 19080 and totals['fees'] == 520,
          f'[{shape}] 两张实际签出单、两次搬运费、合计付款 19080',
          (len(totals['statements']), totals['paid'], totals['fees']))

    floor = read_floor_map(ledger, PHASE_A_ORDER)
    check(floor == {
        'a-one': {'state': 'released', 'slips': ['wave-1'], 'grade': 1, 'units': 3},
        'a-zero': {'state': 'released', 'slips': ['wave-1'], 'grade': 0, 'units': 2},
        'a-two': {'state': 'released', 'slips': ['wave-2'], 'grade': 2, 'units': 1},
    }, f'[{shape}] 实际释放卷与凭证去向一一对应', floor)

    # 重启后用全新 Ledger 连接复查全部状态。
    restarted = Ledger(db_path)
    back1 = run(restarted, 'receipt', {'order': PHASE_A_ORDER, 'slip': 'wave-1'})
    back2 = run(restarted, 'receipt', {'order': PHASE_A_ORDER, 'slip': 'wave-2'})
    check(back1['fingerprint'] == r1['fingerprint'] and back2['fingerprint'] == r2['fingerprint'],
          f'[{shape}] 重启后两张凭证可复查且指纹不变')
    restart_floor = read_floor_map(restarted, PHASE_A_ORDER)
    check(restart_floor == floor, f'[{shape}] 重启后纸卷去向/未交清单一致')
    store = run(restarted, 'store-check', {})
    check(store['state'] == 'sound', f'[{shape}] SQLite 台账完整性 ok', store['integrity'])

    summary = {
        'shape': shape, 'db': str(db_path.relative_to(ROOT)),
        'stamp': audited['stamp'], 'kappa': audited['kappa'],
        'card_fingerprint': card['fingerprint'], 'card_kappa': card['kappa'],
        'cells': audited['cells'],
        'receipts': {slip: {'fingerprint': rec['fingerprint'], 'gross': rec['gross'],
                            'fee': rec['fee'], 'payout': rec['payout'],
                            'rolls': [line['roll'] for line in rec['rolls']]}
                     for slip, rec in (('wave-1', r1), ('wave-2', r2))},
        'floor': floor,
        'totals': {'paid': totals['paid'], 'fees': totals['fees'],
                   'slips': [s['slip'] for s in totals['statements']]},
    }
    (RUN_DIR / f'phase-a-{shape}.json').write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True), encoding='utf-8')
    return summary


def calibration_shapes_equivalent() -> dict:
    print('\n=== 校准不变量：整包 / 不均匀拆片 / 乱序重发 ===')
    ledger = Ledger(RUN_DIR / 'calibration-check.sqlite')
    reports = {shape: run(ledger, 'audit', audit_body(PHASE_A_REV, shape))
               for shape in ('whole', 'split', 'shuffled-resend')}
    base = reports['whole']
    for shape, report in reports.items():
        check(report['kappa'] == base['kappa'] == '3/4',
              f'{shape}: κ 与整包完全一致 ({report["kappa"]})')
        check(report['stamp'] == base['stamp'], f'{shape}: 规范指纹与整包一致')
        check(report['cells'] == base['cells'] and report['weight'] == base['weight'],
              f'{shape}: 全局九格矩阵与支持权重一致')
        check(len(report['files']) >= 1, f'{shape}: 各分片原始抽审仍可查')
    # 期望档差为零的常量批次：保留收件/支持度，但绝不能发卡。
    constant = {
        'revision': 'constant-only', 'start': 1, 'end': 9,
        'packets': [{'key': 'one', 'rows': [
            {'uid': 'c1', 'station': 's', 'revision': 'constant-only', 'day': 2,
             'weight': 3, 'reference': 2, 'predicted': 2, 'state': 'blind'},
            {'uid': 'c2', 'station': 's', 'revision': 'constant-only', 'day': 3,
             'weight': 7, 'reference': 2, 'predicted': 2, 'state': 'blind'}]}]}
    view = run(ledger, 'audit', constant)
    check(view['kappa'] is None and view['expected_distance'] == 0 and view['weight'] == 10,
          '期望档差为零时 κ=None 且保留支持权重 10', view)
    blocked = run(ledger, 'activate', {'audit': view, 'rates': [100, 100, 100], 'fee': 1})
    check(blocked['state'] == 'blocked', '零期望批次被核准线拦住，不能发卡', blocked)
    try:
        run(ledger, 'card', {'revision': 'constant-only'})
        check(False, '被拦版本不应写入卡片台账')
    except Exception as exc:  # Missing -> 404
        check(type(exc).__name__ == 'Missing', '被拦版本在台账中查无此卡', type(exc).__name__)
    return reports


# ---------------------------------------------------------------------------
# 第二幕：历史已结凭证 + 补入另一卷复核 + 新补单身份重传两卷原收货单
# ---------------------------------------------------------------------------

B_ORDER = 'legacy-order-7'
B_REV = 'legacy-exact-34'
B_NOTE = {
    'order': B_ORDER, 'revision': B_REV,
    'rolls': [{'roll': 'known-1', 'mass': 2}, {'roll': 'late-2', 'mass': 3}],
}
B_EV_K = evidence(B_ORDER, 'known-1', 1, 'measure-known-1', B_REV, day=12)
B_EV_L = evidence(B_ORDER, 'late-2', 2, 'measure-late-2', B_REV, day=12)
OLD_SLIP = 'old-cashbook-page'
NEW_SLIP = 'supplement-2026-12'


def drive_phase_b() -> dict:
    print('\n=== 第二幕 / 历史凭证 + 新补单身份重传两卷原单 ===')
    db_path = RUN_DIR / 'phase-b.sqlite'
    db_path.unlink(missing_ok=True)
    ledger = Ledger(db_path)

    audited = run(ledger, 'audit', audit_body(B_REV, 'whole'))
    activated = run(ledger, 'activate',
                    {'audit': audited, 'rates': [4350, 3010, 1725], 'fee': 90})
    check(activated['state'] == 'active' and activated['card']['kappa'] == '3/4',
          '固定一张已正确核准的卡（κ=3/4, fee=90）')
    card = activated['card']

    run(ledger, 'arrival', B_NOTE)
    run(ledger, 'inspect', B_EV_K)

    # 旧账：一张在新保护上线前已经签出的凭证，直接按原契约入账（保留首单金额与卡片）。
    arrived = bill(B_NOTE)
    old_receipt = payout(card, arrived, {'known-1': inspection(B_EV_K)},
                         {'order': B_ORDER, 'slip': OLD_SLIP, 'rolls': ['known-1']})
    with ledger.open(modify=True) as journal:
        journal.put('payout', B_ORDER, OLD_SLIP, old_receipt)
    old_read = run(ledger, 'receipt', {'order': B_ORDER, 'slip': OLD_SLIP})
    check((old_read['gross'], old_read['fee'], old_read['payout']) == (6020, 90, 5930),
          '历史首单金额保留：known-1 等级1 × 计费重量2 = 6020，费90，付5930',
          (old_read['gross'], old_read['fee'], old_read['payout']))
    check(old_read['card'] == card['fingerprint'], '历史凭证仍引用原核准卡指纹')

    # 次日补入另一卷的独立复核。
    run(ledger, 'inspect', B_EV_L)

    # 按新的补单身份提交包含两卷的原收货单 + 全部到货证据；选卷由程序决定。
    supplement_body = dict(B_NOTE, slip=NEW_SLIP, checks=[B_EV_K, B_EV_L])
    signed = run(ledger, 'dispatch', supplement_body)
    check(signed['state'] == 'signed', '新补单 dispatch 签出', signed['state'])
    check(signed['selected'] == ['late-2'],
          '程序只选新复核且未结的 late-2；历史凭证里的 known-1 被排除', signed['selected'])
    check(signed['already_settled'] == ['known-1'],
          '原订单下已结算实体卷进入已结清单而非付款行', signed['already_settled'])
    new_receipt = signed['receipt']
    check((new_receipt['gross'], new_receipt['fee'], new_receipt['payout']) == (5175, 90, 5085),
          '补单金额：late-2 等级2 × 固定重量3 × 1725 = 5175，再扣一次搬运费90，付5085',
          (new_receipt['gross'], new_receipt['fee'], new_receipt['payout']))
    check(new_receipt['card'] == card['fingerprint']
          and new_receipt['revision'] == B_REV,
          '补单沿用原收货单版本与同一评级卡')
    check([line['roll'] for line in new_receipt['rolls']] == ['late-2'],
          '补单凭证只含 late-2，绝无 known-1')

    # 同一补单请求重试：只能读到原已确认凭证。
    retry = run(ledger, 'dispatch', supplement_body)
    check(retry['state'] == 'confirmed' and retry['receipt']['fingerprint'] == new_receipt['fingerprint'],
          '补单请求重试读回原凭证，不产生第二张补单')

    # 整张原收货单再次重传、甚至再换一个新补单号：两卷都已结 -> 等待态且不建凭证。
    reupload = run(ledger, 'dispatch', dict(B_NOTE, slip='reupload-another-number',
                                            checks=[B_EV_K, B_EV_L]))
    check(reupload['state'] == 'waiting' and reupload['selected'] == [],
          '再次整单重传+新补单号：无未结合格卷，返回 waiting 且不签空单', reupload['state'])
    with ledger.open() as journal:
        stray = journal.find('payout', B_ORDER, 'reupload-another-number')
    check(stray is None,
          '多余补单号没有在台账留下任何结款凭证')

    # 读回两次实际结款与纸卷去向。
    read_old = run(ledger, 'receipt', {'order': B_ORDER, 'slip': OLD_SLIP})
    read_new = run(ledger, 'receipt', {'order': B_ORDER, 'slip': NEW_SLIP})
    page = run(ledger, 'receipts', {'order': B_ORDER})
    check([r['slip'] for r in page['records']] == [OLD_SLIP, NEW_SLIP],
          'receipts 分页按凭证键读回两次实际结款', [r['slip'] for r in page['records']])
    totals = run(ledger, 'totals', {'order': B_ORDER})
    check((len(totals['statements']), totals['paid'], totals['fees']) == (2, 11015, 180),
          '订单合计：两张凭证、两次搬运费、付款 5930+5085=11015',
          (len(totals['statements']), totals['paid'], totals['fees']))

    floor = read_floor_map(ledger, B_ORDER)
    check(floor == {
        'known-1': {'state': 'released', 'slips': [OLD_SLIP], 'grade': 1, 'units': 2},
        'late-2': {'state': 'released', 'slips': [NEW_SLIP], 'grade': 2, 'units': 3},
    }, '纸卷去向：known-1 走历史凭证、late-2 走新补单，无重复交接', floor)

    duplicate_report = statement_totals([read_old, read_new])
    check(duplicate_report['duplicate_rolls'] == [],
          '会计对账口径下两卷均无跨凭证重复使用', duplicate_report['duplicate_rolls'])

    mailer = run(ledger, 'mailer', {'order': B_ORDER})
    audit_mail = inspect_mailer(mailer)
    check(audit_mail['issued'] == 2 and audit_mail['checked'] == 2
          and audit_mail['duplicate_rolls'] == [] and audit_mail['payout'] == 11015,
          '收货单信封/会计核验：2 张凭证、2 份现场证据、0 重复卷、总额 11015', audit_mail)
    close = run(ledger, 'register-close', {'orders': [B_ORDER]})
    check(close['requires_review'] is False and close['payout'] == 11015,
          '结账登记无需重复使用复核，金额一致', close)

    # 旧的手工 settle 入口同样补上跨单重复交接拦截（同一 slip 重试仍允许）。
    try:
        run(ledger, 'settle', {'order': B_ORDER, 'slip': 'double-handover', 'rolls': ['known-1']})
        check(False, '旧 settle 入口拒绝已在历史凭证释放的卷')
    except ValueError as exc:
        check('already settled on slip' in str(exc) and OLD_SLIP in str(exc),
              '旧 settle 入口拦截重复交接并指出原凭证', str(exc))
    with ledger.open() as journal:
        blocked_slip = journal.find('payout', B_ORDER, 'double-handover')
    check(blocked_slip is None,
          '被拦截的 settle 未留下半张/任何凭证')
    same_retry = run(ledger, 'settle', {'order': B_ORDER, 'slip': OLD_SLIP, 'rolls': ['known-1']})
    check(same_retry['fingerprint'] == old_read['fingerprint'],
          '历史凭证自身的同请求重试仍只读回原凭证')

    # 重启复查。
    restarted = Ledger(db_path)
    check(run(restarted, 'receipt', {'order': B_ORDER, 'slip': OLD_SLIP})['payout'] == 5930
          and run(restarted, 'receipt', {'order': B_ORDER, 'slip': NEW_SLIP})['payout'] == 5085,
          '重启后两张实际结款金额可复查')
    check(read_floor_map(restarted, B_ORDER) == floor, '重启后纸卷去向不变')
    check(run(restarted, 'totals', {'order': B_ORDER})['paid'] == 11015,
          '重启后会计合计不变')

    summary = {'db': str(db_path.relative_to(ROOT)), 'card_fingerprint': card['fingerprint'],
               'old_slip': OLD_SLIP, 'new_slip': NEW_SLIP,
               'old': {k: old_read[k] for k in ('gross', 'fee', 'payout', 'fingerprint')},
               'new': {k: new_receipt[k] for k in ('gross', 'fee', 'payout', 'fingerprint')},
               'floor': floor, 'totals': {'paid': totals['paid'], 'fees': totals['fees']}}
    (RUN_DIR / 'phase-b.json').write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True), encoding='utf-8')
    return summary


def main() -> int:
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    print('Rolltally 端到端复跑（策略：部分当日出货 + 剩余卷补单，每张签出单一次搬运费）')
    print(f'工作目录: {RUN_DIR}')
    calibration_shapes_equivalent()
    whole_summary = drive_phase_a('whole')
    split_summary = drive_phase_a('split')

    print('\n=== 第一幕跨形态比对 ===')
    comparable = {key: whole_summary[key] for key in
                  ('stamp', 'kappa', 'card_fingerprint', 'cells', 'receipts', 'floor', 'totals')}
    split_comparable = {key: split_summary[key] for key in comparable}
    check(comparable == split_comparable,
          '整包与不均匀拆片：核准、卡片内容、凭证、去向、费用结果完全相同')
    print('  whole  card:', whole_summary['card_fingerprint'])
    print('  split  card:', split_summary['card_fingerprint'])
    print('  whole  totals:', whole_summary['totals'])
    print('  split  totals:', split_summary['totals'])

    phase_b = drive_phase_b()

    report = {'checks': CHECKS, 'failures': FAILURES,
              'phase_a_whole': whole_summary, 'phase_a_split': split_summary, 'phase_b': phase_b}
    (RUN_DIR / 'report.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True), encoding='utf-8')

    print(f'\n合计断言 {CHECKS} 项，失败 {len(FAILURES)} 项。')
    if FAILURES:
        print('失败项:')
        for label in FAILURES:
            print('  -', label)
        print(f'\n证据与数据库见 {RUN_DIR}')
        return 1
    print('全部通过：校准对打包方式不变；部分/补单策略与费用、释放去向、重启状态均正确。')
    print(f'证据 JSON 与 SQLite 台账见 {RUN_DIR}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
