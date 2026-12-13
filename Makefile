.PHONY: sidecar-setup sidecar frontend-install frontend-dev tauri-dev

sidecar-setup:
	cd sidecar && uv sync

sidecar:
	cd sidecar && uv run python run.py --port 8765

frontend-install:
	cd frontend && npm install

frontend-dev:
	cd frontend && npm run dev

tauri-dev:
	cd src-tauri && cargo tauri dev
