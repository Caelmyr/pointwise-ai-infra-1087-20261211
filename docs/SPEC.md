# 接口与数据契约

## 评级卡抽审

`audit` 的输入含评级 `revision`、含端点的日窗口 `start` 和 `end`、以及 `packets`。每包有 `key`、`rows`。每笔抽审有 `uid`、`station`、`revision`、`day`、`reference`、`predicted`、`weight`、`state`。档位为从好到坏的 `0`、`1`、`2`。复查权重是正整数。`blind` 是当期的独立评级，`practice` 用于值班训练，`padding` 的权重为零且两个档位均为 `null`。`intake` 和 `intake-trace` 可追踪签收与被筛掉的抽审。相同抽审身份的规范内容只算一次，内容冲突需供应站核对。

核准 `activate` 接收 `audit` 结果、三档整数分费率 `rates` 和每张实际出货单的整数分手续费 `fee`。当前采用线是协议里的 `3/4`。`card` 按版本读回已保存的费率、抽审指纹、模型生效依据及卡片自身指纹。封后同版本内容固定。`terminals` 可单看各站对盲审样本的差异和档位覆盖。

## 纸卷释放

`arrival` 绑定一个已核准评级卡，接收每卷的 `roll` 和 `mass`。`inspect` 记下该订单下原纸卷的独立复核票，含 `order`、`roll`、`revision`、`independent`、`grade` 和 `day`。费率按独立物检档位和收货时登记的计费重量乘积累加。`settle` 收 `order`、`slip` 和纸卷 ID 列表 `rolls`，选的卷都须有同一份订单下的独立证据，实际回执含参与的纸卷、凭证号、费用与应付。回执就是装卸放行及会计结款依据。

`receipt` 查一张原始结款回执，`receipts` 可按 `after` 续页，`totals` 汇总已签出的金额与费用。`floor` 显示待复核、已具备证据、已释放的纸卷。`crane-check` 将扫码得到的实际吊运记录与已释放卷的重量对账。会计外发 `mailer`，接收方可用 `check-mailer` 检查订单、独立现场证据、卡片和支付内容是否相符。

CLI 入口从文件或标准输入读一个 UTF-8 JSON 对象。HTTP 用 `POST /desk/<动作>` 和 `Content-Type: application/json` 接收相同的数据。`GET /routes` 给出动作列表。不存在的凭证是 404，源内容冲突是 409，非法业务请求是 422。
