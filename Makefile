SHELL := /bin/bash
.DEFAULT_GOAL := help
UV ?= uv

.PHONY: help setup sync web-install web-guidance screen-install tailcat up demo e2e screenshots test build screen-build down clean impeccable

help:
	@echo "Loop PoC — universal Agent OAuth + tailcat + A2A + A2UI"
	@echo ""
	@echo "  make setup     install backend/frontend deps and probe tailcat (degrades if unavailable)"
	@echo "  make web-guidance  self-check and wire up modern Web guidance (needs Node >= 22)"
	@echo "  make up       start Keycloak, tunnel, backend and frontend"
	@echo "  make demo     API-level smoke test: auth -> orchestration -> two gates -> revocation"
	@echo "  make e2e     Playwright browser end-to-end verification"
	@echo "  make screenshots  auto-capture console states as PNG into screenshots/en + zh"
	@echo "  make test    pytest unit and integration tests"
	@echo "  make build   build console front-end assets"
	@echo "  make screen-build  build the independent coloured 3D ops-screen"
	@echo "  make down    stop and clean up processes/containers"
	@echo "  make clean   stop and remove generated artifacts"
	@echo "  make impeccable [URL]  Impeccable front-end rendering check (pass a dev URL for the render pass)"

setup: sync web-install screen-install tailcat

sync:
	$(UV) sync --extra dev

web-install:
	cd web && npm install --no-audit --no-fund --loglevel=error

screen-install:
	cd ops-screen && npm install --no-audit --no-fund --loglevel=error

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

screenshots:
	bash screenshots/screenshot.sh

test:
	$(UV) run pytest -q

build:
	cd web && npm run build

screen-build:
	cd ops-screen && npm run build

down:
	bash scripts/stop-demo.sh

clean: down
	rm -rf web/dist ops-screen/dist .mwg artifacts/audit.jsonl artifacts/*.png

impeccable:
	bash scripts/impeccable.sh $(URL)
