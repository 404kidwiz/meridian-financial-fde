.PHONY: setup bench dev install test build benchmark smoke
setup: install
bench: benchmark

install:
	cd backend && uv sync --frozen
	cd frontend && pnpm install --frozen-lockfile

dev: install
	bash scripts/dev.sh

test: install
	cd backend && uv run --frozen pytest -q
	cd frontend && pnpm test && pnpm build

build: install
	cd frontend && pnpm build

smoke:
	cd backend && uv run --frozen python ../scripts/smoke.py

benchmark:
	cd backend && uv run --frozen python ../scripts/benchmark.py
