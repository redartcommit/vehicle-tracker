# Vehicle Tracker MCP server

Lets Claude answer questions about your vehicles: where one is, how it's doing, its fault codes, its latest trip,
how much it was driven, and a link to its live dashboard.

| File | What it does |
| --- | --- |
| `server.py` | Serves the tools over the network, and checks who is signed in |
| `tools.py` | The seven tools |
| `api_client.py` | Asks the tracker API, as the signed-in person |
| `formatting.py` | Turns the API's answers into plain text |

It runs on AWS Lambda. `run.sh` starts it, and [infra/mcp.tf](../infra/mcp.tf) sets it up. To add it to Claude, use the address
from `terraform output mcp_url`, with the client ID from `terraform output cognito_claude_client_id`.

It holds no vehicle data and no keys of its own. Every request carries the person's own sign-in on to the API,
which decides what they may see.

## Run the tests

    uv run pytest
