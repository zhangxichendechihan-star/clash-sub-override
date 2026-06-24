#!/usr/bin/env sh
set -eu

python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install .

echo "安装完成：$(pwd)/.venv/bin/clash-sub-override"

