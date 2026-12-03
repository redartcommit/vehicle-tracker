#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MCP="$ROOT/vehicle-tracker-mcp"
BUILD="$ROOT/build/mcp-lambda"

rm -rf "$BUILD" && mkdir -p "$BUILD"
cd "$MCP"
uv export --frozen --no-dev --no-hashes --no-emit-project --quiet -o "$ROOT/build/mcp-requirements.txt"
uv pip install --quiet --target "$BUILD" \
  --python-platform aarch64-manylinux2014 --python-version 3.14 \
  --only-binary :all: -r "$ROOT/build/mcp-requirements.txt"
cp -r "$MCP/src/vehicle_tracker_mcp" "$BUILD/vehicle_tracker_mcp"
find "$BUILD" -name __pycache__ -prune -exec rm -rf {} +
cp "$MCP/run.sh" "$BUILD/run.sh" && chmod +x "$BUILD/run.sh"
echo "Built $BUILD"