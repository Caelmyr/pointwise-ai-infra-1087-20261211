# 接口与数据契约

## 评级卡抽审

`audit` 的输入含评级 `revision`、含端点的日窗口 `start` 和 `end`、以及 `packets`。每包有 `key`、`rows`。每笔抽审有 `uid`、`station`、`revision`、`day`、`reference`、`predicted`、`weight`、`state`。档位为从好到坏的 `0`、`1`、`2`。复查权重是正整数。`blind` 是当期的独立评级，`practice` 用于值班训练，`padding` 的权重为零且两个档位均为 `null`。`intake` 和 `intake-trace` 可追踪签收与被筛掉的抽审。相同抽审身份的规范内容只算一次，内容冲突需供应站核对。

评估只纳入 `revision` 相同、`start <= day <= end`（含端点）且 `state=blind` 的规范唯一记录；练习、填充、越窗、异版本记录不进矩阵。先把同批全部记录汇总成**全局九格**参考档×预测档配对权重矩阵 `cells`（每格累加复查权重），再在该全局矩阵上计算二次加权 Cohen κ：实测档差 `O = Σ (i-j)^2 cells[i][j]`，随机期望档差 `E = Σ (i-j)^2 r_i c_j`，其中 `r_i`、`c_j` 是两边各自的**全局边际质量**（加权行/列和），`κ = 1 - N·O/E`（`N` 为入评总权重，全部用 `Fraction` 精确有理数）。因此整包、乱序、不均匀拆片或相同记录重传得到的 `kappa`、`stamp`、卡片内容必须完全相同；`files` 里保留各分片自己的原始诊断分，仅供站内下钻，不参与核准。结果与协议线 `3/4` 做精确比较，`κ >= 3/4` 即核准（恰好相等也发卡）。`E=0`（全部入评权重落在同一档位的对角格）时 `kappa=null`，报告仍返回 `weight`、`cells`、`observed_distance`、`expected_distance` 等收件与支持度情况；`activate` 对 `null` 或低于线的结果返回 `blocked`，不写卡片台账。

核准 `activate` 接收 `audit` 结果、三档整数分费率 `rates` 和每张实际出货单的整数分手续费 `fee`。当前采用线是协议里的 `3/4`。`card` 按版本读回已保存的费率、抽审指纹、模型生效依据及卡片自身指纹。封后同版本内容固定。`terminals` 可单看各站对盲审样本的差异和档位覆盖。

## 纸卷释放与自动收货入口

`arrival` 绑定一个已核准评级卡，接收每卷的 `roll` 和 `mass`（原收货单固定计费重量；同一 `order` 重传内容必须逐字一致，改重量即 `409`）。`inspect` 记下该订单下原纸卷的独立复核票，含 `order`、`roll`、`revision`、`independent`、`grade` 和 `day`；同一卷重复提交相同证据只算一次，异值或同一独立复查身份挂到另一卷均拒收（`409`/`422`）。费率按独立物检档位和收货时登记的计费重量乘积累加。

`dispatch`（别名 `advance`；`settle` 请求不带 `rolls` 时也进入同一策略）是收货站的正常入口，落实**部分当日出货 + 剩余卷补单**策略：请求体即原收货单字段（`order`、`revision`、`rolls`）加本次签出凭证身份 `slip`，可选 `checks`/`evidence` 证据批。程序在一个即时事务内登记原单与证据，然后自动选出“有同订单同版本合格独立复核、且未出现在该订单任何已签凭证（含历史导入凭证）中”的全部卷，按卷号排序签出**一张**凭证，每单扣一次卡片固定 `fee`；调用方不能选卷或指定拆单。返回 `signed`（含 `receipt`、`selected`、`waiting`、`already_settled`、签后 `floor`）、`confirmed`（同一 `slip` 重试，只读回原已确认凭证）或 `waiting`（当前无合格新卷，不建凭证并给出缺证据清单）。

`settle` 收 `order`、`slip` 和纸卷 ID 列表 `rolls` 的低层显式结款仍保留：选的卷都须有同一份订单下的独立证据，且若某卷已在另一张凭证中释放则拒绝（`422`，并指出原 `slip`）；同一 `slip` 的完全相同重试经不可变台账读回原凭证，同键异内容为 `409`。实际回执含参与的纸卷、凭证号、费用与应付，回执就是装卸放行及会计结款依据。

`receipt` 查一张原始结款回执，`receipts` 可按 `after` 续页，`totals` 汇总已签出的金额与费用。`floor` 显示待复核、已具备证据、已释放的纸卷及各自凭证号。`crane-check` 将扫码得到的实际吊运记录与已释放卷的重量对账。会计外发 `mailer`，接收方可用 `check-mailer` 检查订单、独立现场证据、卡片和支付内容是否相符；`register-close` 与 `compare-books`/`reconcile-deposits` 等对账入口保留。

CLI 入口从文件或标准输入读一个 UTF-8 JSON 对象。HTTP 用 `POST /desk/<动作>` 和 `Content-Type: application/json` 接收相同的数据，`GET /routes` 给出动作列表（含 `dispatch`、`advance`）。不存在的凭证是 404，源内容冲突是 409，非法业务请求是 422。
