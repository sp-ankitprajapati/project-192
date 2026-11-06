#!/usr/bin/env bash
# Runs once when the codespace is created (and again after a rebuild).
set -euo pipefail

# uv: fast Python package and project manager (https://docs.astral.sh/uv/)
if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
export PATH="$HOME/.local/bin:$PATH"

# Create .venv and install the project plus dev tools from pyproject.toml
uv sync

echo "post-create done: $(uv --version)"
echo "claude: $(claude --version 2>/dev/null || echo 'not on PATH yet, open a new terminal')"
