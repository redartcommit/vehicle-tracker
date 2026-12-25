"""Before the dashboard's page sends a sign-in, the browser asks the API for permission. If nothing answers, the whole page stops working."""
import pytest
from fastapi.testclient import TestClient

from app.handlers import admin, api

DASHBOARD = "https://sammy-telematics.surge.sh"


def ask_permission(app, method, path, page):
    headers = {"Origin": page, "Access-Control-Request-Method": method, "Access-Control-Request-Headers": "authorization,content-type"}
    return TestClient(app).options(path, headers=headers)


@pytest.mark.parametrize("app, method, path", [
    (api.app, "GET", "/me"),
    (api.app, "GET", "/vehicles"),
    (api.app, "GET", "/vehicles/car1/status"),
    (api.app, "POST", "/vehicles/car1/dashboard-ticket"),
    (admin.app, "GET", "/admin/overview"),
    (admin.app, "POST", "/admin/people"),
    (admin.app, "PUT", "/admin/vehicles/car1"),
])
def test_browsers_may_call_the_api_from_the_dashboard_only(app, method, path):
    for page in (DASHBOARD, "http://localhost:8000"):
        answer = ask_permission(app, method, path, page)
        assert answer.status_code == 200 and answer.headers["access-control-allow-origin"] == page
        assert "authorization" in answer.headers["access-control-allow-headers"]
    assert ask_permission(app, method, path, "https://evil.example").status_code == 400
