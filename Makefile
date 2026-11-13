SHELL := /bin/bash
.DEFAULT_GOAL := help
UV ?= uv

.PHONY: help setup sync web-install web-guidance tailcat up demo e2e test build down clean

help:
	@echo "Loop PoC —— 通用 Agent OAuth + tailcat + A2A + A2UI"
	@echo ""
	@echo "  make setup    安装后端/前端依赖并构建 tailcat"
	@echo "  make web-guidance  自检并接入现代 Web 指南（需 Node >= 22）"
	@echo "  make up       启动 Keycloak、隧道、后端与前端"
	@echo "  make demo     API 级冒烟：授权→编排→双门→撤销"
	@echo "  make e2e      Playwright 浏览器端到端验证"
	@echo "  make test     pytest 单元与集成测试"
	@echo "  make build    构建前端产物"
	@echo "  make down     停止并清理进程/容器"
	@echo "  make clean    停止并清理生成物"

setup: sync web-install tailcat

sync:
	$(UV) sync --extra dev

web-install:
	cd web && npm install

web-guidance: web-install
	bash scripts/mwg-bootstrap.sh

tailcat:
	bash scripts/bootstrap.sh

up:
	bash scripts/run-demo.sh

demo:
	bash scripts/demo.sh

e2e:
	bash scripts/e2e.sh

test:
	$(UV) run pytest -q

build:
	cd web && npm run build

down:
	bash scripts/stop-demo.sh

clean: down
	rm -rf web/dist .mwg artifacts/audit.jsonl artifacts/*.png
