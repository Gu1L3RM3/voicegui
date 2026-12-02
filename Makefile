.PHONY: setup contracts check check-engine check-worker check-ui check-tauri build install uninstall

setup:
	cd engine && uv sync --frozen
	cd engine/workers/qwen && uv sync --frozen
	npm ci

contracts:
	cd engine && uv run python -m voicegui.api.contract
	npm run types

check: check-engine check-worker check-ui check-tauri

check-engine:
	cd engine && uv run pytest

check-worker:
	@if [ -d engine/workers/qwen/tests ]; then cd engine/workers/qwen && uv run pytest; fi

check-ui:
	npm run typecheck -w ui && npm test -w ui

check-tauri:
	cd src-tauri && cargo test

build:
	npx tauri build --no-bundle

install:
	scripts/install.sh

uninstall:
	scripts/uninstall.sh
