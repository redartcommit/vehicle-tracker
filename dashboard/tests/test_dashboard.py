"""High-priority checks for the dashboard: a real browser, a pretend API, no AWS.

    pip install pytest playwright
    playwright install chromium
    pytest dashboard/tests

Each test opens the page against the pretend API below and checks one thing a user would notice if it broke.
"""
import base64, functools, http.server, json, os, pathlib, threading, time, urllib.parse

import pytest
from playwright.sync_api import sync_playwright

DASHBOARD = pathlib.Path(__file__).resolve().parent.parent
API = "https://api.test.example"
CORS = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "*"}
# Optional, for machines without internet: a folder holding the CDN libraries by file name, and a browser to use.
LIBS, CHROME = os.environ.get("DASH_LIBS"), os.environ.get("DASH_CHROME")


def reading(vehicle, vin, **changes):
    """One status answer, shaped like GET /vehicles/{id}/status."""
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    status = {"id": vehicle, "vin": vin, "time": now, "latitude": 27.77, "longitude": -82.64, "speedMph": 0, "rpm": 800,
              "coolantC": 88, "fuelPercent": 63, "batteryVolts": 14.1, "odometerMiles": 53655, "faultCodes": [],
              "onBattery": False, "fuelRateGph": 0.4}
    return {**status, **changes}


class PretendApi:
    """Answers the page's requests and remembers each one, so a test can check what was asked and with which pass."""

    def __init__(self, cars, admin=False):
        self.cars, self.admin = cars, admin     # cars: {vehicle id: status dict, or None for "no readings yet"}
        self.calls, self.slow, self.signed_out = [], {}, False

    def answer(self, route):
        request = route.request
        url = urllib.parse.urlparse(request.url)
        name = url.path.rsplit("/", 1)[-1]
        if url.hostname in ("localhost", "127.0.0.1"):
            return route.continue_()
        if name == "mqtt.min.js":
            return route.abort()                                             # no live stream in tests: the page falls back to asking
        if "cdnjs" in url.hostname or "jsdelivr" in url.hostname:            # the libraries: from the CDN, or from a local folder
            local = LIBS and pathlib.Path(LIBS) / name
            return route.fulfill(path=str(local)) if local and local.exists() else route.continue_()
        if url.path == "/oauth2/token":                                      # Cognito: trade the refresh token for an access token
            id_token = "e30." + base64.urlsafe_b64encode(json.dumps({"email": "art@example.com"}).encode()).decode().rstrip("=") + ".s"
            return self.send(route, {"access_token": "ACCESS", "id_token": id_token, "expires_in": 3600}, wrap=False)
        if not request.url.startswith(API):
            return route.abort()                                             # map tiles, the VIN decoder: not needed here
        if request.method == "OPTIONS":
            return route.fulfill(status=204, headers=CORS)

        body = json.loads(request.post_data) if request.post_data else None
        self.calls.append({"method": request.method, "path": url.path, "pass": request.headers.get("authorization"), "body": body})
        if self.signed_out:
            return self.send(route, {"detail": "sign in"}, 401, wrap=False)
        parts = url.path.strip("/").split("/")
        if url.path == "/me":
            return self.send(route, {"userId": "u1", "admin": self.admin})
        if url.path == "/vehicles":
            return self.send(route, {"vehicles": [{"id": car, "vin": None, "deviceId": None, "createdAt": "x"} for car in self.cars]})
        if url.path == "/admin/overview" and self.admin:
            people = [{"userId": "u1", "email": "art@example.com", "admin": True, "status": "CONFIRMED", "enabled": True}]
            return self.send(route, {"people": people, "vehicles": [{"id": car, "vin": None, "ownerId": "u1", "deviceId": None} for car in self.cars], "trackers": []})
        if url.path == "/admin/people" and self.admin and request.method == "POST":
            taken = body["email"] == "taken@example.com"
            return self.send(route, {"detail": "someone with that email is already invited"}, 409, wrap=False) if taken else self.send(route, {}, 201)
        if parts[:2] == ["admin", "vehicles"] and self.admin:
            return self.send(route, {})
        if len(parts) == 3 and parts[2] == "status" and self.cars.get(parts[1]):
            time.sleep(self.slow.get(parts[1], 0))
            return self.send(route, self.cars[parts[1]])
        return self.send(route, {"detail": "not found"}, 404, wrap=False)

    def send(self, route, data, status=200, wrap=True):
        route.fulfill(status=status, headers=CORS, content_type="application/json", body=json.dumps({"data": data} if wrap else data))

    def paths(self):
        return [call["path"] for call in self.calls]


@pytest.fixture(scope="session")
def site():
    """Serve the dashboard folder on a free local port."""
    quiet = type("Quiet", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None})
    server = http.server.ThreadingHTTPServer(("localhost", 0), functools.partial(quiet, directory=str(DASHBOARD)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://localhost:{server.server_port}/"
    server.shutdown()


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"] if CHROME else [])
        yield browser
        browser.close()


@pytest.fixture
def open_dashboard(site, browser):
    """open_dashboard(api, ...) loads the page and returns it once the loading screen is out of the way."""
    contexts = []

    def start(api, width=1440, height=900, signed_in=True, link="", car=None):
        context = browser.new_context(viewport={"width": width, "height": height})
        contexts.append(context)
        context.route("**/*", api.answer)
        page = context.new_page()
        page.errors = []
        page.on("pageerror", lambda error: page.errors.append(str(error)))
        if signed_in:
            saved = {"vt.api": API, "vt.device": car or next(iter(api.cars)), "vt.refresh": "REFRESH", "vt.email": "art@example.com"}
            page.add_init_script("".join(f"localStorage.setItem({json.dumps(k)}, {json.dumps(json.dumps(v))});" for k, v in saved.items()))
        page.goto(site + link)
        page.wait_for_timeout(1200)
        page.evaluate("document.getElementById('splash')?.click()")        # skip the loading screen
        page.wait_for_selector("#splash", state="detached")
        return page

    yield start
    for context in contexts:
        context.close()


def text(page, element_id):
    return page.text_content("#" + element_id).strip()


def test_owner_with_one_car_lands_on_it(open_dashboard):
    api = PretendApi({"my-car": reading("my-car", None)})
    page = open_dashboard(api)
    assert page.get_attribute("#phone", "data-view") == "home"
    assert text(page, "title") == "my-car" and text(page, "fuelPct") == "63%"
    assert not page.is_visible('nav [data-go="admin"]') and not page.is_visible('nav [data-go="fleet"]')   # no fleet, not an admin
    assert {call["pass"] for call in api.calls} == {"Bearer ACCESS"}       # every request carries the sign-in token
    assert page.errors == []


def test_admin_lands_on_the_fleet_and_sees_the_admin_page(open_dashboard):
    api = PretendApi({"van-1": reading("van-1", None), "van-2": reading("van-2", None, speedMph=40, rpm=2000), "van-3": None}, admin=True)
    page = open_dashboard(api)
    assert page.get_attribute("#phone", "data-view") == "fleet"
    assert page.locator("#vrows .vrow").count() == 3
    assert page.is_visible('nav [data-go="admin"]')
    assert page.errors == []


def test_switching_cars_carries_nothing_over(open_dashboard):
    """Open a car, then one with no readings. Nothing of the first may stay, even if its answer arrives late."""
    api = PretendApi({"van-1": reading("van-1", "1FTBW2CM5HKA00001"), "new-car": None}, admin=True)
    page = open_dashboard(api, car="van-1")
    page.evaluate("sammy.showPage('home')")
    page.wait_for_function("document.getElementById('vin6').textContent === '1FTBW2'")
    api.slow["van-1"] = 0.6                                                # van-1's next answer will arrive after the switch
    page.evaluate("sammy.startUpdating(); sammy.openVehicle('new-car')")
    page.wait_for_timeout(1500)
    assert text(page, "title") == "new-car" and text(page, "vin6") == "NEW-CAR"
    assert text(page, "fuelPct") == "—" and text(page, "odo") == "—"
    assert "No readings" in text(page, "upd")
    assert page.errors == []


def test_link_from_claude_uses_its_ticket_and_one_car_only(open_dashboard):
    api = PretendApi({"my-car": reading("my-car", None)})
    page = open_dashboard(api, signed_in=False, link=f"#api={API}&v=my-car&t=TICKET")
    assert text(page, "fuelPct") == "63%"
    assert {call["pass"] for call in api.calls} == {"Bearer TICKET"}
    assert "/vehicles" not in api.paths() and "/me" not in api.paths()      # a ticket is for one vehicle: never ask for the list
    assert "#" not in page.url                                              # the ticket is wiped from the address bar
    assert page.errors == []
    
def test_someone_new_only_has_to_sign_in(open_dashboard):
    page = open_dashboard(PretendApi({}), signed_in=False)
    assert page.is_visible("#btnSignIn")
    assert page.input_value("#inApi").startswith("https://")                # filled in already: nobody has to know it
    assert page.errors == []


def test_a_link_cannot_send_your_sign_in_to_another_api(open_dashboard, site):
    page = open_dashboard(PretendApi({"my-car": reading("my-car", None)}))
    asked = []
    page.on("request", lambda request: asked.append(request.url))
    page.goto(site.replace("localhost", "127.0.0.1") + "#api=https://evil.example&v=my-car&t=TICKET")   # links are only checked off localhost
    page.wait_for_timeout(2500)
    assert page.evaluate("sammy.settings.apiUrl") == API
    assert not [url for url in asked if url.startswith("https://evil.example")]

def test_admin_invite_sends_the_right_request(open_dashboard):
    api = PretendApi({"van-1": reading("van-1", None)}, admin=True)
    page = open_dashboard(api)
    page.click('nav [data-go="admin"]')
    page.fill('form[data-form="invite"] input[name=email]', "driver@example.com")
    page.click('form[data-form="invite"] button')
    page.wait_for_selector("text=Invite sent to driver@example.com.")
    sent = [call for call in api.calls if call["method"] == "POST"]
    assert sent == [{"method": "POST", "path": "/admin/people", "pass": "Bearer ACCESS", "body": {"email": "driver@example.com", "admin": False}}]
    # A refused invite has to say why, and leave the form usable
    page.fill('form[data-form="invite"] input[name=email]', "taken@example.com")
    page.click('form[data-form="invite"] button')
    page.wait_for_selector("text=Someone with that email is already invited.")
    assert page.is_enabled('form[data-form="invite"] button')
    assert page.errors == []


def test_admin_enters_the_mileage_of_a_car_that_reports_none(open_dashboard):
    api = PretendApi({"old-car": reading("old-car", None, odometerMiles=214012.3, odometerIsEstimated=True),
                      "new-car": reading("new-car", None)}, admin=True)
    page = open_dashboard(api)
    page.click('nav [data-go="admin"]')
    page.fill('form[data-form="car"] input[name=mileage]', "600000")        # too high: the browser stops it
    page.click('form[data-form="car"] button')
    assert not [call for call in api.calls if call["method"] == "PUT"]
    page.fill('form[data-form="car"] input[name=mileage]', "599999.9")
    page.click('form[data-form="car"] button')
    page.wait_for_selector("text=Saved.")
    sent = [(call["path"], call["body"]) for call in api.calls if call["method"] == "PUT"]
    assert sent == [("/admin/vehicles/old-car", {"mileage": 599999.9})]

    page.fill("#carSearch", "new-car")
    page.press("#carSearch", "Enter")
    assert "53,655 mi, reported by the car" in text(page, "adminBody")       # this one doesn't need it
    assert page.locator('form[data-form="car"] input[name=mileage]').count() == 0
    page.evaluate("sammy.openVehicle('old-car')")
    page.wait_for_function("document.getElementById('odo').textContent === '214,012'")
    assert text(page, "odoNote") == "(est.)" and text(page, "tOdoAt") == "Estimated from GPS"
    page.evaluate("sammy.openVehicle('new-car')")
    page.wait_for_function("document.getElementById('odo').textContent === '53,655'")
    assert text(page, "odoNote") == "" and text(page, "tOdoAt") == ""
    assert page.errors == []


def test_expired_sign_in_asks_you_to_sign_in_again(open_dashboard):
    api = PretendApi({"my-car": reading("my-car", None)})
    page = open_dashboard(api)
    api.signed_out = True                                                   # from now on the API answers 401
    page.evaluate("sammy.startUpdating()")
    page.wait_for_selector("#setup.on")
    assert "Sign in again" in text(page, "setupErr")
    assert page.errors == []


def at(seconds_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - seconds_ago))


ONLINE = {"id": "rated-E", "online": True, "since": at(3600)}


def test_losing_the_tracker_mid_drive_never_says_parked(open_dashboard):
    """Readings stop while driving: first "checking", then "offline" once AWS says so. The needles stop too."""
    driving = reading("my-car", None, speedMph=42, rpm=2000, tracker=ONLINE, carLink=True, onBattery=True, trackerBatteryVolts=4.0)
    api = PretendApi({"my-car": driving})
    page = open_dashboard(api)
    assert text(page, "trackerWord") == "Online" and "4.0 V, good" in text(page, "trackerNote")
    assert text(page, "liveState").startswith("Driving")

    quiet = {**driving, "time": at(16)}                                     # 16 seconds of silence
    api.cars["my-car"] = quiet
    page.evaluate("sammy.startUpdating()")
    page.wait_for_function("document.getElementById('trackerWord').textContent.includes('checking')")
    assert "Parked" not in text(page, "liveState")
    page.wait_for_function("document.getElementById('gSpeed').textContent === '0'")

    api.cars["my-car"] = {**quiet, "tracker": {**ONLINE, "online": False, "since": at(1)}}
    page.wait_for_function("document.getElementById('trackerWord').textContent.startsWith('Offline since')")
    assert "4.0 V" in text(page, "trackerNote") and "Parked" not in text(page, "liveState")
    page.evaluate("sammy.showPage('alerts')")
    assert "went offline while the engine was running" in text(page, "alertRows")
    assert page.errors == []


def test_parked_car_shows_when_its_last_values_were_measured(open_dashboard):
    parked = reading("my-car", None, speedMph=None, rpm=None, coolantC=None, tracker=ONLINE, carLink=True, onBattery=True,
                     trackerBatteryVolts=3.4, statTimes={"fuelPercent": at(1800), "batteryVolts": at(1800), "odometerMiles": at(1800)})
    page = open_dashboard(PretendApi({"my-car": parked}))
    assert text(page, "fuelPct") == "63%" and text(page, "fuelAsOf").startswith("As of ")
    assert "low" in text(page, "trackerNote")
    page.evaluate("sammy.showPage('alerts')")
    assert "Tracker battery is low" in text(page, "alertRows") and "unplugged" not in text(page, "alertRows")
    assert page.errors == []


def test_adapter_out_says_so_and_keeps_the_location(open_dashboard):
    page = open_dashboard(PretendApi({"my-car": reading("my-car", None, speedMph=None, rpm=None, coolantC=None, tracker=ONLINE,
                                                        carLink=False, onBattery=False)}))
    assert text(page, "trackerWord") == "Can't reach the car"
    assert "27.77" in page.get_attribute("#mapLink", "href")
    assert page.errors == []


def test_car_without_a_tracker_says_so_and_raises_no_tracker_alerts(open_dashboard):
    """Its last reading said the adapter was out and the board was nearly empty. Neither matters once the tracker is gone."""
    old = reading("my-car", None, time=at(3 * 86400), rpm=700, faultCodes=["P0420"], tracker=None, carLink=False, onBattery=True, trackerBatteryVolts=3.2)
    api = PretendApi({"my-car": old, "just-moved": {**old, "id": "just-moved", "time": at(2), "speedMph": 40}}, admin=True)
    page = open_dashboard(api)
    assert "No tracker · last seen 3 days ago" in text(page, "vrows") and "Driving" not in text(page, "vrows")
    page.evaluate("sammy.showPage('alerts')")
    alerts = text(page, "alertRows")
    assert "P0420" in alerts                                                # the car's own problem stays
    assert not [word for word in ("Tracker", "Not reporting", "offline") if word in alerts]
    page.evaluate("sammy.openVehicle('my-car')")
    page.wait_for_function("document.getElementById('trackerWord').textContent === 'Not installed'")
    assert "Battery" not in text(page, "trackerNote") and text(page, "fuelPct") == "63%"

    page.evaluate("s => sammy.LiveUpdates.receive(s)", reading("my-car", None, carLink=True))   # a live reading: it has one again
    assert text(page, "trackerWord") == "Online"
    assert page.errors == []


def test_tracker_dropping_is_pushed_without_a_new_reading(open_dashboard):
    api = PretendApi({"my-car": reading("my-car", None, rpm=0, tracker=ONLINE, carLink=True, onBattery=True, trackerBatteryVolts=4.0)})
    page = open_dashboard(api)
    gone = {**ONLINE, "online": False, "since": at(-1)}
    api.cars["my-car"] = {**api.cars["my-car"], "tracker": gone}
    page.evaluate("s => sammy.LiveUpdates.receive(s)", {"id": "my-car", "tracker": gone})
    assert text(page, "trackerWord").startswith("Offline since")
    assert text(page, "fuelPct") == "63%"                                   # the last reading is still there
    page.evaluate("s => sammy.LiveUpdates.receive(s)", {**api.cars["my-car"], "time": at(-5), "tracker": None})   # a newer reading: it's back
    assert text(page, "trackerWord") == "Online"
    assert page.errors == []
