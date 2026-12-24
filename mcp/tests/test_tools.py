"""The tools end to end, with a pretend tracker API behind them."""
import asyncio

import httpx2
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from vehicle_tracker_mcp import api_client
from vehicle_tracker_mcp.tracker import mcp


@pytest.fixture
def ask(monkeypatch):
    """Call a tool while the API gives this answer. Returns the tool's text and the request it made."""
    def ask(tool_name, answer, status_code=200, **arguments):
        requests = []

        def tracker_api(request):
            requests.append(request)
            return httpx2.Response(status_code, json={"data": answer})

        monkeypatch.setattr(api_client, "http_client", httpx2.AsyncClient(transport=httpx2.MockTransport(tracker_api)))
        result = asyncio.run(mcp.call_tool(tool_name, arguments))
        return result.content[0].text, requests[0]
    return ask


def test_a_tool_asks_as_the_signed_in_person(ask):
    api_client.caller_token.set("PERSONS-TOKEN")
    text, request = ask("get_vehicle_faults", {"faults": []}, vehicle_id="car1")
    assert text == "No fault codes reported."
    assert request.url.path == "/vehicles/car1/faults"
    assert request.headers["authorization"] == "Bearer PERSONS-TOKEN"


def test_usage_covers_a_week_unless_told_otherwise(ask):
    answer = {"id": "car1", "days": 7, "usage": {"trips": 0}}
    _, request = ask("get_vehicle_usage", answer, vehicle_id="car1")
    assert request.url.params["days"] == "7"
    _, request = ask("get_vehicle_usage", answer, vehicle_id="car1", days=30)
    assert request.url.params["days"] == "30"


def test_the_dashboard_link_carries_its_ticket_after_the_hash(ask):
    answer = {"id": "car1", "ticket": "FACTS.SIGNATURE", "expiresAt": "2026-12-24T21:00:00+00:00"}
    text, request = ask("get_dashboard_link", answer, vehicle_id="car1")
    assert request.method == "POST" and request.url.path == "/vehicles/car1/dashboard-ticket"
    address, details = text.splitlines()[0].split("#")
    assert "FACTS" not in address and "t=FACTS.SIGNATURE" in details


def test_a_refusal_is_explained_in_plain_words(ask):
    with pytest.raises(ToolError, match="doesn't belong to the signed-in account"):
        ask("get_vehicle_status", None, status_code=403, vehicle_id="someone-elses-car")
