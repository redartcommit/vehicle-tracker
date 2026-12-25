# Vehicle Tracker

A DIY vehicle telematics system, modeled on fleet gateways like Samsara's. A small board in the car reads its location and
engine data and sends them over cellular to a serverless backend on AWS. You can see them on a live dashboard, or ask Claude.

## How it works

```
car ── OBD adapter ──Bluetooth──▶ tracker (ESP32 + LTE-M modem + GPS)
                                      │  MQTT, signed in with its own certificate
                                      ▼
                                 AWS IoT Core
                 a reading arrives │        │ a tracker connects or drops
                                   ▼        ▼
                             ingest Lambda  presence Lambda
                                   │        │
                                   ├────────┴──▶ live updates ──▶ dashboard
                                   ▼
                               DynamoDB ◀── nightly rollup Lambda
                                   │
                          API and admin Lambdas ──▶ dashboard
                                   │
                              MCP server ──▶ Claude
```

- **Trackers sign in with certificates, people with Amazon Cognito.** Each tracker may publish only to its own topic.
  Owners see their own vehicles; admins see all of them.
- **A tracker and a vehicle are separate things.** The tracker reads the car's VIN, so moving it to another car starts
  saving under that car by itself.
- **Older cars get a mileage too.** Many made before 2021 don't report one, so an admin enters it once and GPS adds the miles.
- **A short dead zone loses nothing.** Readings wait on the board, up to 100 of them (under 2 minutes of driving), and go
  out when the connection returns. When it's full, the oldest go first.
- **Every Lambda has its own role,** with only the permissions it needs.

## Where things are

| Folder | What it is |
| --- | --- |
| `firmware/lilygo/` | The program on the board (LilyGO T-SIM7000G, PlatformIO) |
| `api/` | The code behind six Lambdas (Python, FastAPI) |
| `mcp/` | The MCP server that lets Claude answer questions about your vehicles |
| `dashboard/` | The live dashboard: plain HTML, CSS and JavaScript, no build step |
| `infra/` | Everything on AWS, in Terraform |
| `scripts/` | Building the Lambdas, and setting up trackers and owners |

Every part follows the same idea: something triggers it, it works something out, and it talks to the outside.

```
api/app/
  handlers/   one file per Lambda: what starts it
  logic/      works things out, touches nothing outside
  access/     who may do what
  services/   talks to DynamoDB, Cognito, IoT Core and Sketchfab

dashboard/js/
  pages/      one file per page
  logic/      what the readings mean, in plain words
  services/   talks to the API, Cognito and the live stream
  drawing/    puts things on the screen
```

A Lambda has the same name everywhere: `handlers/presence.py`, `infra/presence.tf` and `sammy-telemetry-presence` on AWS.
The one exception is `ingest`, which AWS knows as `sammy-telemetry-iot-ingest`.

In the code, a **vehicle** is the car, a **tracker** is the board and an **adapter** is the OBD plug.
Stored data and messages call the tracker `device_id`.

## The API

| Method | Path | Who | What it answers |
| --- | --- | --- | --- |
| GET | `/health` | anyone | Is it running? |
| GET | `/me` | signed in | Who am I? |
| GET | `/vehicles` | signed in | My vehicles, or all of them for an admin |
| GET | `/vehicles/{id}/status` | owner, admin or ticket | The latest reading, and whether the tracker is online |
| GET | `/vehicles/{id}/location` | owner, admin or ticket | The latest position |
| GET | `/vehicles/{id}/faults` | owner, admin or ticket | Recent fault codes |
| GET | `/vehicles/{id}/trips/latest` | owner, admin or ticket | The latest trip in the last 24 hours |
| GET | `/vehicles/{id}/usage?days=7` | owner, admin or ticket | Driving, idling, distance and fuel, up to 90 days |
| GET | `/vehicles/{id}/model-link` | owner, admin or ticket | A download link for the dashboard's 3D car |
| POST | `/vehicles/{id}/dashboard-ticket` | owner or admin | A 15-minute pass that reads one vehicle |
| GET | `/admin/overview` | admin | Every person, vehicle and tracker |
| POST | `/admin/people` | admin | Invite someone |
| PUT | `/admin/vehicles/{id}` | admin | Register a vehicle, set its owner, tracker or mileage |

## Run the tests

    python3.12 -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    playwright install chromium
    pytest api
    pytest dashboard/tests
    cd mcp && uv run pytest

They use stand-ins for AWS and the API, so they never touch the real ones.

## Deploy to AWS

`infra/terraform.tfvars` (never committed) holds three values: `ticket_secret`, `sketchfab_token` and `dashboard_url`.

    aws sso login --profile tracker
    export AWS_PROFILE=tracker
    ./scripts/build_lambda.sh
    ./scripts/build_mcp_lambda.sh
    cd infra
    terraform init
    terraform apply

The dashboard is published on its own: see [dashboard/README.md](dashboard/README.md).

## Set up a tracker

    python scripts/provision_device.py my-tracker

This gives the tracker its own certificate and writes `firmware/secrets.h`, which holds its private key and is never committed.
Then open `firmware/lilygo` in PlatformIO and upload it to the board. `firmware/lilygo/include/config.h` holds its settings.

The first reading with a VIN makes the vehicle. To choose the vehicle's name and owner yourself:

    python scripts/assign.py my-tracker my-car --owner you@example.com
