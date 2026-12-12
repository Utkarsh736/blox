#!/usr/bin/env python3
"""CLI entry for the Blox sidecar."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.main import run_sidecar
import argparse


def main():
    parser = argparse.ArgumentParser(description="Blox local sidecar")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0, help="0 = ephemeral")
    args = parser.parse_args()
    run_sidecar(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
