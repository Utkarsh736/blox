.PHONY: sidecar-setup sidecar frontend-install frontend-dev tauri-dev check

sidecar-setup:
	cd sidecar && uv sync

sidecar:
	cd sidecar && uv run python run.py --port 8765

frontend-install:
	cd frontend && npm install

frontend-dev:
	cd frontend && npm run dev

tauri-dev:
	@command -v cargo-tauri >/dev/null || { \
		echo "Tauri CLI not found. Install it with:"; \
		echo "  cargo install tauri-cli --version '^2'"; \
		exit 1; \
	}
	cd src-tauri && cargo tauri dev

check:
	cd sidecar && uv run python -m compileall -q app db pipeline interview providers voice
	cd frontend && npm run build
	cd src-tauri && cargo check
