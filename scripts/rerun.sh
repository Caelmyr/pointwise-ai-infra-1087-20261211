#!/usr/bin/env bash
# Rolltally 本机复跑：全部单元测试 + 端到端两幕复跑脚本。
# 用法: bash scripts/rerun.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${ROOT}"
export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:${PYTHONPATH}}"

echo '== 1/2 单元测试（含 tests/test_end_to_end_chain.py）=='
python3 -m unittest discover -s tests -v

echo
echo '== 2/2 端到端复跑：整包/拆片校准 -> 核准 -> dispatch -> 实际签出；历史补单 =='
python3 "${SCRIPT_DIR}/reproduce_chain.py"

echo
echo '复跑证据:'
echo "  ${ROOT}/var/repro/report.json"
echo "  ${ROOT}/var/repro/phase-a-whole.json"
echo "  ${ROOT}/var/repro/phase-a-split.json"
echo "  ${ROOT}/var/repro/phase-b.json"
