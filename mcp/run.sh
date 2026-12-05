#!/bin/bash
# Lambda Web Adapter runs this once per Lambda instance, then forwards requests to it.
cd "$LAMBDA_TASK_ROOT"
exec python3 -m uvicorn vehicle_tracker_mcp.remote_app:app --host 127.0.0.1 --port "${AWS_LWA_PORT:-8080}"