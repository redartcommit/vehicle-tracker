# Vehicle Tracker

A DIY vehicle telematics system modeled on fleet gateways like Samsara's. A LilyGO T-SIM7000G (ESP32 + LTE-M modem with GPS) reads location and engine data from the car's OBD-II port through an ELM327 adapter and sends it over cellular to a serverless API on AWS.

## Architecture

Device (ESP32 + SIM7000G + ELM327) -> API Gateway (HTTP API) -> Lambda (FastAPI + Mangum) -> DynamoDB

- Telematics table: readings, keyed by device_id + timestamp
- Devices table: SHA-256 hashes of device keys, never the keys themselves
- Infrastructure is defined in Terraform (`infra/`)

## API

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| POST | /telematics | X-Device-Key | Send a reading |
| GET | /vehicles/{id}/location | none yet (read key planned) | Latest location |
| GET | /vehicles/{id}/faults | none yet (read key planned) | Recent fault codes |
| GET | /health | none | Health check |

## Run locally

    python3.12 -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    cd api
    echo "DEV_DEVICE_KEY=dev-key" > .env
    pytest -v
    uvicorn app.main:app --reload --env-file .env

## Deploy to AWS

    aws sso login --profile tracker
    export AWS_PROFILE=tracker
    ./scripts/build_lambda.sh
    cd infra && terraform init && terraform apply

## Provision devices

    python scripts/provision_device.py car1 car2 --replace

Each device gets a random key. Only its hash goes to DynamoDB; the plain key is written to `firmware/secrets*.h`, which is gitignored.

## Test with a fake device

    export API_URL="$(cd infra && terraform output -raw api_url)"
    python scripts/fake_devices.py firmware/secrets_car1.h --count 5 --interval 2
    curl "$API_URL/vehicles/car1/location"

## Roadmap

- Read key on the GET endpoints
- MCP server so an AI assistant can query the fleet
- Firmware for the real board
- Trips, idle time, fuel estimate, geofencing
