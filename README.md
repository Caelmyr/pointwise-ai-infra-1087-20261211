# Rolltally 回收纸卷入库与结款

收货员接收不同站点的盲审校对，质检台核准外观评级卡。会计按独立现场检查和原收货单上的重量结款，装卸台依据同一张结款凭证确认已经释放的纸卷。

## 本机运行

在项目根目录用 Python 3.11 标准库执行。

```sh
export PYTHONPATH=src
python3 -m unittest discover -s tests -v
python3 -m rolltally demo
python3 -m rolltally bench --rows 239 --repeat 4
python3 -m rolltally fuzz --rounds 32
python3 -m rolltally serve
```

在另一个终端查询接口，或通过 HTTP 接收抽审文件。

```sh
curl -fsS http://127.0.0.1:22320/healthz
curl -fsS http://127.0.0.1:22320/routes
curl -fsS -H 'Content-Type: application/json' --data-binary @examples/blind-audit.json http://127.0.0.1:22320/desk/audit
```

现场 CLI 可从文件或标准输入取 JSON。全局 `--db` 放在动作之前，默认 `var/receiving.sqlite`。

```sh
mkdir -p var
python3 -m rolltally audit --input examples/blind-audit.json > var/paper-audit.json
python3 -c 'import json; from pathlib import Path; rate=json.loads(Path("examples/rates.json").read_text()); rate["audit"]=json.loads(Path("var/paper-audit.json").read_text()); print(json.dumps(rate))' | python3 -m rolltally activate
python3 -m rolltally arrival --input examples/arrival.json
python3 -m rolltally inspect --input examples/inspection.json
python3 -m rolltally settle --input examples/settle.json
python3 -m rolltally receipt --input examples/settle.json
python3 -m rolltally floor --input examples/arrival.json
```

`bench` 输出真实文件组数、已用复查权重、拟合耗时和峰值内存。`fuzz` 对交付抽审包做固定种子换片、打乱和重传，核对签收指纹与冲突拒收。

## 端到端复跑：校准 → 收货复核 → 结款 → 实际去向

任务要求的完整本机复跑脚本（只用标准库与本仓库代码）：

```sh
export PYTHONPATH=src
python3 scripts/reproduce_chain.py            # 也可 python3 -I scripts/reproduce_chain.py
```

脚本退出码 `0` 表示全部断言通过（当前 84 项），证据 JSON 与 SQLite 台账写在 `var/repro/`：

1. **校准不变量**：同一份九格加权盲审（全局二次加权 Cohen κ 精确等于 `3/4`，权重矩阵 `[[3,0,0],[0,2,0],[0,4,3]]`，实测档差 `O=4`、随机期望档差 `E=192`）分别按整包、不均匀拆片（核心记录 1/2/1 分入三片并混入练习、填充、越窗、异版本记录）和乱序重发上传。三种形态的 `kappa` 都是 `3/4`、规范指纹与九格矩阵相同；恰好达到 `3/4` 核准线可以发卡。另造期望档差为零的常量批次，`kappa=null`、支持权重保留为 10，`activate` 仍返回 `blocked`。
2. **第一幕（整包 vs 拆片，各走完整条链）**：两种形态各自核准同版本卡（卡片指纹相同），对三卷订单用收货正常入口 `dispatch` 分两波推进——第一波只含两卷的独立复核，程序自动把这两卷签进 `wave-1`（`gross=17700`、搬运费 `260`、付 `17440`）；末卷次日复核后第二波补开 `wave-2`（`gross=1900`、费 `260`、付 `1640`）。重试 `wave-1` 只读回原凭证。重启后用新连接复查凭证、`floor` 去向与台账完整性。整包与拆片的卡片指纹、两张凭证指纹/金额、卷→凭证去向、合计（付 `19080`、费 `520`）逐项相同。
3. **第二幕（历史旧账 + 新补单身份重传两卷原单）**：固定一张 κ=`3/4`、费率 `[4350,3010,1725]`、费 `90` 的卡和一张历史已结凭证 `old-cashbook-page`（`known-1` 等级 1、重量 2：`gross=6020`、付 `5930`，卡指纹保留）；补入 `late-2` 的等级 2 独立复核后，以新补单身份 `supplement-2026-12` 提交含两卷的原收货单。`dispatch` 只选未结的 `late-2` 签新单（重量 3：`gross=5175`、费 `90`、付 `5085`），重试读回同一凭证；再换一个新补单号整单重传只得到 `waiting`，不产生空凭证。读回两张实际结款：合计付 `11015`、费 `180`；`known-1→old-cashbook-page`、`late-2→supplement-2026-12`，会计 `statement_totals` 与 `mailer` 核验均无重复卷。旧 `settle` 入口若试图把已释放卷放进新凭证会被 `422/ValueError` 拦截并指明原凭证。

回归测试：

```sh
PYTHONPATH=src python3 -m unittest tests.test_end_to_end_chain -v
```

## 收货正常入口与所选策略

供应商允许两种交割做法，本程序**落实第一种：部分当日出货 + 剩余卷补单**（策略标识 `partial-delivery-supplement`）。理由：收货入口在订单仍有未复核卷时必须能持续推进，先让已取得合格独立物检的卷当日交割与结款，次日复核到位后为剩余卷补开一张结款单；**每张实际签出的单扣一次固定搬运费**。当所有卷都已具备复核时，同一次请求自然只签一张单，与整单策略结果一致。

调用方只提供原收货单和到货（独立复核）证据以及本次签出请求的凭证身份 `slip`，**不能挑选先付哪些卷，也不能指定拆单模式**。`POST /desk/dispatch`（CLI：`python3 -m rolltally dispatch --input body.json`；别名 `advance`；`settle` 不带 `rolls` 时也走同一策略）的请求体：

```json
{
  "order": "return-7",
  "revision": "paper-may-8",
  "rolls": [{"roll": "paper-8", "mass": 2}],
  "slip": "supplement-002",
  "checks": [
    {"order": "return-7", "roll": "paper-8", "revision": "paper-may-8",
     "independent": "press-room-514", "grade": 1, "day": 9}
  ]
}
```

`checks` 也可用 `evidence` 键；已通过 `inspect` 入账的证据无需重传。响应 `state` 为：

- `signed`：本次新签一张凭证，含 `receipt`、程序选定的 `selected`、仍待复核的 `waiting`、已在历史凭证中的 `already_settled` 和签后 `floor`；
- `confirmed`：同一 `slip` 的重试，只返回原已确认凭证（`retry: true`）；
- `waiting`：当前没有“有合格独立复核且未结”的卷，不建任何凭证，`waiting` 列出缺证据的卷。

选卷规则：订单原单固定计费重量与卡版本；卷必须有同订单、同卡版本的独立复核；任何已出现在该订单任意已签凭证（含旧账直接导入的历史凭证）中的实体卷一律排除。金额 = 卡片对应等级整数分费率 × 原单固定重量，再扣本单一次搬运费。发卡、卡片、订单、现场复核、凭证、未交清单全部在 SQLite `entry` 表即时事务中；一次失败整体回滚，不会留下半张结款单，重启后可用 `receipt`/`receipts`/`totals`/`floor`/`store-check` 复查。

## 业务资料

- [接口与数据契约](docs/SPEC.md)
- [入库和结款各层](docs/DESIGN.md)

## 容器运行

```sh
docker compose up -d --build
curl -fsS http://127.0.0.1:22320/healthz
docker compose down
```
