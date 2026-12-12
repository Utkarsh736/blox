.PHONY: sidecar-venv sidecar frontend-install frontend-dev tauri-dev

sidecar-venv:
	cd sidecar && python3 -m venv .venv && . .venv/bin/activate && pip install -U pip && pip install -r requirements.txt

sidecar:
	cd sidecar && . .venv/bin/activate && python run.py --port 8765

frontend-install:
	cd frontend && npm install

frontend-dev:
	cd frontend && npm run dev

tauri-dev:
	cd src-tauri && cargo tauri dev
