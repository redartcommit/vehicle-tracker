from datetime import datetime, timezone

import boto3

from app.handlers import ingest
from app.logic.readings import Reading, VehicleStatus
from app.services.database import READING_DAYS_KEPT, database
from conftest import TELEMATICS, VEHICLES, owner_of


def reading(minute: int, **extra) -> Reading:
    ts = datetime(2026, 12, 3, 12, minute, tzinfo=timezone.utc)
    fields = {"device_id": "tracker1", "ts": ts, "lat": 27.87, "lon": -82.33, }
    return Reading(**{**fields, **extra})  # extra overrides the defaults


def test_every_reading_field_survives_the_round_trip():
    full = reading(
        1,
        speed_mph=42.5, rpm=1800, coolant_c=88.0,
        fuel_pct=13.3, battery_v=14.7, odometer_mi=53654.8,
        vin="WP0ZZZ99ZTS390000",
        fault_codes=["P0420"], on_battery=True, fuel_rate_gph=0.4,
        tracker_battery_v=3.91, car_link=True,
        last_known={"fuel_pct": {"value": 14.1, "time": "2026-12-03T12:00:00Z"}}, estimated_odometer_mi=214000.12345,
    )
    # Guard: if a field is added to Reading, it must be added to this sample too.
    assert full.model_fields_set == set(Reading.model_fields)

    database.save_readings("car1", [full])
    assert database.get_latest_reading("car1") == full

def test_saved_reading_gets_an_expiry_for_ttl():
    r = reading(1)
    database.save_readings("car1", [r])
    # Read the raw item, since expires_at isn't part of the Reading model.
    items = boto3.resource("dynamodb").Table(TELEMATICS).scan()["Items"]
    assert len(items) == 1
    assert items[0]["expires_at"] == int(r.ts.timestamp()) + READING_DAYS_KEPT * 86400


def ids(vehicles):
    return [v["id"] for v in vehicles]


def test_all_vehicles_empty():
    assert database.list_vehicles() == []


def test_all_vehicles_newest_first():
    database.add_vehicle("car1")
    database.add_vehicle("car2")
    vehicles = database.list_vehicles()
    assert ids(vehicles) == ["car2", "car1"]
    assert all(v["createdAt"] for v in vehicles)


def test_all_vehicles_one_entry_per_car():
    database.add_vehicle("car1")
    database.add_vehicle("car1")  # same car, added twice
    assert ids(database.list_vehicles()) == ["car1"]


def test_all_vehicles_respects_limit():
    for i in range(5):
        database.add_vehicle(f"car{i}")
    assert len(database.list_vehicles(limit=3)) == 3


def test_all_vehicles_without_a_date_sort_last():
    boto3.resource("dynamodb").Table(VEHICLES).put_item(Item={"vehicle_id": "old-car"})   # a row with no date
    database.add_vehicle("new-car")
    vehicles = database.list_vehicles()
    assert ids(vehicles) == ["new-car", "old-car"]
    assert vehicles[1]["createdAt"] is None


def test_a_vehicle_that_does_not_exist_is_an_empty_row():
    database.add_vehicle("car1", owner_id="user-1")
    assert owner_of("car1") == "user-1"
    assert database.get_vehicle("nope") == {}


def test_adding_again_keeps_the_owner_and_date():
    database.add_vehicle("car1", owner_id="user-1")
    first = database.list_vehicles()[0]["createdAt"]
    database.add_vehicle("car1")   # added again without naming an owner
    assert owner_of("car1") == "user-1"
    assert database.list_vehicles()[0]["createdAt"] == first


def test_all_vehicles_for_one_owner():
    database.add_vehicle("car1", owner_id="user-1")
    database.add_vehicle("car2", owner_id="user-2")
    database.add_vehicle("car3", owner_id="user-1")
    assert ids(database.list_vehicles(owner_id="user-1")) == ["car3", "car1"]
    assert ids(database.list_vehicles(owner_id="nobody")) == []


def test_assign_links_the_tracker_and_the_car():
    assert database.assign_tracker("tracker1", "car1", vin="W1KAF4GB3NR000000") is True
    assert database.get_tracker("tracker1")["vehicle_id"] == "car1"
    assert database.get_tracker("tracker1")["vin"] == "W1KAF4GB3NR000000"
    assert database.get_vehicle("car1")["device_id"] == "tracker1"
    assert database.find_vehicle_by_vin("W1KAF4GB3NR000000") == "car1"
    assert database.find_vehicle_by_vin("WP0ZZZ99ZTS390000") is None


def test_assigning_again_is_not_a_new_move():
    database.assign_tracker("tracker1", "car1")
    assert database.assign_tracker("tracker1", "car1", vin="W1KAF4GB3NR000000") is False   # same car: only the VIN is learned
    assert database.get_tracker("tracker1")["vin"] == "W1KAF4GB3NR000000"
    assert database.get_vehicle("car1")["device_id"] == "tracker1"


def test_moving_a_tracker_frees_the_old_car():
    database.assign_tracker("tracker1", "car1", vin="W1KAF4GB3NR000000")
    database.assign_tracker("tracker1", "car2", vin="WP0ZZZ99ZTS390000")
    assert "device_id" not in database.get_vehicle("car1")
    assert database.get_vehicle("car2")["device_id"] == "tracker1"
    assert database.get_tracker("tracker1")["vin"] == "WP0ZZZ99ZTS390000"


def test_assign_by_hand_takes_the_cars_known_vin():
    database.add_vehicle("car1", vin="W1KAF4GB3NR000000")
    database.assign_tracker("tracker1", "car1")
    assert database.get_tracker("tracker1")["vin"] == "W1KAF4GB3NR000000"


def test_each_vehicle_keeps_its_own_readings():
    database.save_readings("car1", [reading(0, lat=27.0)])
    database.save_readings("car2", [reading(1, lat=28.0)])   # same tracker, moved to another car
    assert database.get_latest_reading("car1").lat == 27.0
    assert database.get_latest_reading("car2").lat == 28.0


def test_mqtt_ingest_moves_the_tracker():
    database.add_vehicle("my-car", owner_id="user-1")
    database.assign_tracker("tracker1", "my-car")   # by hand, VIN not known yet

    def send(minute, vin):
        msg = {"device_id": "tracker1", "ts": f"2026-12-07T12:{minute:02d}:00Z", "lat": 27.95, "lon": -82.46,
               "speed_mph": minute, "vin": vin, "topic_device": "tracker1"}
        return ingest.handler(msg, None)

    assert send(1, "W1KAF4GB3NR000000") == {"accepted": 1}   # my-car learns its VIN
    assert send(2, "WP0ZZZ99ZTS390000") == {"accepted": 1}   # a car nobody has seen: a new vehicle
    assert send(3, "W1KAF4GB3NR000000") == {"accepted": 1}   # back in my-car, found by its VIN
    other = ingest.new_vehicle_id("WP0ZZZ99ZTS390000")
    assert database.get_latest_reading("my-car").speed_mph == 3
    assert database.get_latest_reading(other).speed_mph == 2
    assert owner_of("my-car") == "user-1" and owner_of(other) is None
    assert database.get_vehicle("my-car")["device_id"] == "tracker1" and "device_id" not in database.get_vehicle(other)


def test_save_then_latest_returns_newest():
    database.save_readings("car1", [reading(0), reading(5, lat=28.0)])
    latest = database.get_latest_reading("car1")
    assert latest.lat == 28.0
    assert latest.ts == datetime(2026, 12, 3, 12, 5, tzinfo=timezone.utc)


def test_resent_reading_does_not_duplicate():
    resent = reading(0, fault_codes=["P0420"])
    database.save_readings("car1", [resent])
    database.save_readings("car1", [resent])  # same vehicle + ts, as if the first send was never acknowledged
    assert len(database.get_readings_with_faults("car1")) == 1


def test_recent_faults_only_returns_readings_with_codes():
    database.save_readings("car1", [reading(0), reading(1, fault_codes=["P0420"]), reading(2)])
    faults = database.get_readings_with_faults("car1")
    assert [f.fault_codes for f in faults] == [["P0420"]]


def test_duplicate_in_same_batch_is_saved_once():
    resent = reading(0, fault_codes=["P0420"])
    database.save_readings("car1", [resent, resent])  # a backlog upload can repeat a reading in one batch
    assert len(database.get_readings_with_faults("car1")) == 1


def test_recent_faults_respects_limit():
    database.save_readings("car1", [reading(m, fault_codes=["P0420"]) for m in range(3)])
    assert len(database.get_readings_with_faults("car1", limit=2)) == 2


def test_readings_between_keeps_the_start_and_drops_the_end():
    database.save_readings("car1", [reading(m) for m in range(10)])
    at = lambda minute: datetime(2026, 12, 3, 12, minute, tzinfo=timezone.utc)
    assert [r.ts.minute for r in database.get_readings("car1", at(3), at(6))] == [3, 4, 5]


def test_daily_totals_live_on_the_vehicle_row_and_leave_the_rest_alone():
    totals = {"trips": 2, "driving_hours": 1.25, "idle_hours": 0.2, "distance_miles": 41.7,
              "fuel_gallons": 1.84, "idle_fuel_gallons": 0.11, "fuel_hours": 1.45}
    database.add_vehicle("car1", vin="WP0ZZZ99ZTS390000", owner_id="user-1")
    database.add_vehicle("car2")
    assert database.get_daily_totals("car1") == {}
    database.save_daily_totals("car1", {"2026-12-03": totals, "2026-12-05": {**totals, "trips": 1}})
    assert database.get_daily_totals("car1") == {"2026-12-03": totals, "2026-12-05": {**totals, "trips": 1}}
    assert database.get_daily_totals("car2") == {}
    assert owner_of("car1") == "user-1" and database.find_vehicle_by_vin("WP0ZZZ99ZTS390000") == "car1"   # the owner and VIN are untouched
    database.add_vehicle("car1", owner_id="user-2")                                                        # and changing them keeps the totals
    assert len(database.get_daily_totals("car1")) == 2
    assert [car["id"] for car in database.list_vehicles(owner_id="user-2")] == ["car1"]


def test_owner_can_be_set_and_taken_away():
    database.add_vehicle("car1", owner_id="user-1")
    database.set_owner("car1", "user-2")
    assert owner_of("car1") == "user-2" and database.list_vehicles()[0]["ownerId"] == "user-2"
    database.set_owner("car1", None)
    assert owner_of("car1") is None and database.list_vehicles(owner_id="user-2") == []


def test_all_devices_lists_every_tracker_with_its_car():
    database.add_tracker("tracker2")
    database.assign_tracker("tracker1", "car1", vin="WP0ZZZ99ZTS390000")
    assert [(d["id"], d["vehicleId"], d["vin"]) for d in database.list_trackers()] == [
        ("tracker1", "car1", "WP0ZZZ99ZTS390000"), ("tracker2", None, None)]


def test_last_known_values_survive_while_parked():
    database.assign_tracker("tracker1", "car1")

    def send(minute, **values):
        ingest.handler({"device_id": "tracker1", "ts": f"2026-12-07T12:{minute:02d}:00Z", "lat": 27.95, "lon": -82.46,
                     "topic_device": "tracker1", **values}, None)

    send(1, fuel_pct=40.0, battery_v=14.2, odometer_mi=53654.8, rpm=700)   # engine on
    send(2, battery_v=12.6)                                                # only the battery answers
    send(3)                                                                # engine off
    send(4)
    status = VehicleStatus.from_reading("car1", database.get_latest_reading("car1"))
    assert (status.fuelPercent, status.batteryVolts, status.odometerMiles) == (40.0, 12.6, 53654.8)
    assert {name: t.minute for name, t in status.statTimes.items()} == {
        "fuelPercent": 1, "batteryVolts": 2, "odometerMiles": 1}
    assert status.time.minute == 4 and status.rpm is None     # location is current, and an old rpm is never repeated
    assert database.get_latest_reading("car1").fuel_pct is None              # the reading itself still says what the car really sent


def test_tracker_online_keeps_only_the_newest_change():
    at = lambda minute: datetime(2026, 12, 23, 15, minute, tzinfo=timezone.utc)
    database.assign_tracker("tracker1", "car1")
    assert database.set_tracker_online("tracker1", True, at(1)) is True
    assert database.set_tracker_online("tracker1", False, at(5)) is True
    assert database.set_tracker_online("tracker1", True, at(3)) is False       # an older event, delivered late
    assert database.set_tracker_online("tracker1", False, at(5)) is False      # the same event, delivered twice
    assert database.get_tracker("tracker1")["online"] is False and database.get_tracker("tracker1")["vehicle_id"] == "car1"
    assert database.set_tracker_online("some-browser", True, at(6)) is False   # not a tracker: no row is made for it
    assert database.get_tracker("some-browser") == {}


def test_faults_are_found_without_reading_the_healthy_ones():
    database.save_readings("car1", [reading(0, fault_codes=["P0420"])] + [reading(m) for m in range(1, 40)])
    asked = []
    real = database._telematics.query
    database._telematics.query = lambda **request: asked.append(real(**request)) or asked[-1]
    try:
        assert [r.fault_codes for r in database.get_readings_with_faults("car1")] == [["P0420"]]
    finally:
        del database._telematics.query
    assert sum(page["ScannedCount"] for page in asked) == 1      # one reading looked at, not forty
    assert len(database.get_readings("car1", datetime(2026, 12, 3, tzinfo=timezone.utc))) == 40   # and the copy never shows up as a reading
