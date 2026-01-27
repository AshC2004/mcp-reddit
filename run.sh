#!/bin/bash
cd "$(dirname "$0")"
exec uv run --with-requirements requirements.txt -- python3 main.py
