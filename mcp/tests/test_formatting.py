from vehicle_tracker_mcp.formatting import (
    format_faults, format_location, format_status, format_trip, format_usage, format_vehicles,
)

# Shaped exactly like the API's /status response.
STATUS = {
    "id": "car1", "vin": "WP0ZZZ99ZTS390000", "time": "2026-12-05T23:40:10+00:00",
    "latitude": 27.87, "longitude": -82.33,
    "speedMph": 35.0, "rpm": 1800, "coolantC": 90.0,
    "fuelPercent": 13.3, "batteryVolts": 14.7, "odometerMiles": 53654.8,
    "faultCodes": ["P0420"], "onBattery": False, "fuelRateGph": 0.4,
}

TRIP = {
    "startTime": "2026-12-05T23:00:00+00:00", "endTime": "2026-12-05T23:30:00+00:00",
    "distanceMiles": 15.0, "drivingMinutes": 30, "averageSpeedMph": 30.0,
    "maxSpeedMph": 62.1, "fuelUsedGallons": 0.5, "averageMpg": 30.0,
}

# Shaped exactly like the usage in the API's /usage response.
USAGE = {
    "trips": 9, "distanceMiles": 212.4, "drivingMinutes": 431, "idleMinutes": 96, "idlePercent": 18,
    "fuelUsedGallons": 9.84, "idleFuelGallons": 0.81, "averageMpg": 21.6,
}


def test_status_shows_the_main_readings():
    text = format_status(STATUS)
    assert "car1" in text
    assert "WP0ZZZ99ZTS390000" in text
    assert "13.3%" in text
    assert "14.7 V" in text
    assert "53654.8 mi" in text
    assert "194 °F" in text          # 90 °C converted
    assert "P0420" in text


def test_status_has_a_maps_link_to_the_location():
    assert "maps.apple.com/?q=27.87,-82.33" in format_status(STATUS)


def test_status_handles_an_old_reading_with_missing_values():
    old = {**STATUS, "vin": None, "fuelPercent": None, "batteryVolts": None,
           "odometerMiles": None, "coolantC": None, "faultCodes": []}
    text = format_status(old)
    assert "unknown" in text
    assert "Fault codes: none" in text


def test_trip_summary():
    text = format_trip("car1", TRIP)
    assert "15.0 mi in 30 min" in text
    assert "30.0 mpg" in text


def test_trip_without_fuel_data():
    trip = {**TRIP, "fuelUsedGallons": None, "averageMpg": None}
    assert "Fuel economy: unknown" in format_trip("car1", trip)


def test_location():
    location = {"time": "2026-12-05T23:40:10+00:00", "latitude": 27.87, "longitude": -82.33, "speedMph": None}
    text = format_location("car1", location)
    assert "27.87, -82.33" in text
    assert "unknown mph" in text


def test_faults_and_vehicles():
    assert format_faults([]) == "No fault codes reported."
    assert "P0420" in format_faults([{"time": "t", "codes": ["P0420"]}])
    assert format_vehicles([]) == "No vehicles found."
    text = format_vehicles([
        {"id": "car1", "createdAt": "2026-12-06T20:00:00+00:00", "vin": "W1KAF4GB3NR000000"},
        {"id": "old", "createdAt": None, "vin": None},
    ])
    assert "car1 (VIN W1KAF4GB3NR000000, registered 2026-12-06T20:00:00+00:00)" in text
    assert "old (VIN unknown, registered unknown)" in text


def test_usage_summary():
    text = format_usage("car1", 7, USAGE)
    assert "last 7 days" in text and "Trips: 9" in text and "212.4 mi" in text
    assert "Driving time: 7 hr 11 min" in text
    assert "Idle time: 1 hr 36 min (18% of engine-on time)" in text
    assert "0.81 gal" in text and "21.6 mpg" in text


def test_usage_with_no_driving_or_no_fuel_data():
    assert format_usage("car1", 7, {**USAGE, "trips": 0}) == "car1 wasn't driven in the last 7 days."
    text = format_usage("car1", 7, {**USAGE, "fuelUsedGallons": None, "idleFuelGallons": None, "averageMpg": None})
    assert "Fuel used: unknown" in text and "Fuel economy: unknown" in text


def test_status_says_how_old_a_remembered_value_is():
    parked = {**STATUS, "statTimes": {"fuelPercent": "2026-12-05T22:10:00+00:00", "batteryVolts": STATUS["time"]}}
    text = format_status(parked)
    assert "Fuel: 13.3% (last known, measured 2026-12-05T22:10:00+00:00)" in text
    assert "Battery: 14.7 V\n" in text      # measured with this reading, so nothing extra to say


def test_status_says_when_the_odometer_is_an_estimate():
    text = format_status({**STATUS, "odometerMiles": 214012.3, "odometerIsEstimated": True})
    assert "Odometer: 214012.3 mi (estimated from GPS" in text
    assert "estimated" not in format_status(STATUS)


def test_status_says_when_the_tracker_went_offline():
    tracker = {"id": "tracker1", "online": False, "since": "2026-12-23T19:51:00.000Z"}
    text = format_status({**STATUS, "tracker": tracker, "trackerBatteryVolts": 3.4, "carLink": False})
    assert "Tracker: offline since 2026-12-23T19:51:00.000Z" in text and "Tracker battery: 3.4 V" in text
    assert "can't reach the car's OBD adapter" in text
    assert "Tracker" not in format_status(STATUS)      # nothing known yet, so nothing claimed


def test_status_says_when_no_tracker_is_installed():
    text = format_status({**STATUS, "tracker": None, "trackerBatteryVolts": 3.4, "carLink": False})
    assert "Tracker: none installed" in text
    assert "battery: 3.4" not in text and "can't reach" not in text
