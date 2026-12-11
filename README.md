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

## 业务资料

- [接口与数据契约](docs/SPEC.md)
- [入库和结款各层](docs/DESIGN.md)

## 容器运行

```sh
docker compose up -d --build
curl -fsS http://127.0.0.1:22320/healthz
docker compose down
```
