.PHONY: sidecar-setup sidecar frontend-install frontend-dev tauri-dev tauri-build check

sidecar-setup:
	cd sidecar && uv sync

sidecar:
	cd sidecar && uv run python run.py --port 8765

frontend-install:
	cd frontend && npm install

frontend-dev:
	cd frontend && npm run dev

tauri-dev:
	cd src-tauri && ../frontend/node_modules/.bin/tauri dev

tauri-build:
	cd src-tauri && ../frontend/node_modules/.bin/tauri build

check:
	cd sidecar && uv run python -m compileall -q app db pipeline interview providers voice
	cd frontend && npm run build
	cd src-tauri && cargo check
