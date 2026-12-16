.PHONY: setup bench dev install test build benchmark smoke voice-model
setup: install
bench: benchmark

install:
	cd backend && uv sync --frozen
	cd frontend && pnpm install --frozen-lockfile

voice-model:
	cd backend && uv run --frozen python -m app.voice.read_model

dev: install voice-model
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
