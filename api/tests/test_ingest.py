from app.handlers.ingest import handler, new_vehicle_id
from app.services.database import database
from conftest import owner_of

MY_VIN = "W1KAF4GB3NR000000"
OTHER_VIN = "WP0ZZZ99ZTS390000"


def send(minute=0, **extra):
    """One MQTT message from tracker1, as the IoT rule hands it to the Lambda."""
    reading = {"device_id": "tracker1", "ts": f"2026-12-07T12:{minute:02d}:00Z", "lat": 27.95, "lon": -82.46, **extra}
    return handler({**reading, "topic_device": "tracker1"}, None)


def test_new_vin_makes_a_vehicle_and_saves_under_it():
    assert send(vin=MY_VIN, speed_mph=30) == {"accepted": 1}
    car = new_vehicle_id(MY_VIN)
    assert database.get_latest_reading(car).speed_mph == 30
    assert database.get_vehicle(car)["device_id"] == "tracker1"
    assert owner_of(car) is None   # no owner yet, so only admins see it


def test_same_vin_stays_in_the_same_vehicle():
    send(0, vin=MY_VIN)
    send(1, vin=MY_VIN)
    send(2)   # the car didn't answer the VIN this time
    assert database.get_latest_reading(new_vehicle_id(MY_VIN)).ts.minute == 2


def test_tracker_moved_to_another_car_keeps_the_data_apart():
    send(0, vin=MY_VIN, speed_mph=10)
    send(1, vin=OTHER_VIN, speed_mph=50)   # plugged into a different car
    mine, other = new_vehicle_id(MY_VIN), new_vehicle_id(OTHER_VIN)
    assert database.get_latest_reading(mine).speed_mph == 10
    assert database.get_latest_reading(other).speed_mph == 50
    assert "device_id" not in database.get_vehicle(mine)
    send(2, vin=MY_VIN, speed_mph=20)      # and back again
    assert database.get_latest_reading(mine).speed_mph == 20
    assert database.get_tracker("tracker1")["vehicle_id"] == mine


def test_known_vin_goes_to_the_vehicle_that_has_it():
    database.add_vehicle("my-car", vin=MY_VIN, owner_id="user-1")
    send(vin=MY_VIN)
    assert database.get_latest_reading("my-car") is not None
    assert owner_of("my-car") == "user-1"


def test_vehicle_assigned_by_hand_learns_its_vin():
    database.assign_tracker("tracker1", "my-car")   # scripts/assign.py, no VIN given
    send(vin=MY_VIN)
    assert database.get_vehicle("my-car")["vin"] == MY_VIN
    assert database.get_latest_reading("my-car") is not None
    assert database.list_vehicles()[0]["id"] == "my-car" and len(database.list_vehicles()) == 1   # no second vehicle made


def test_no_vehicle_and_no_vin_is_dropped():
    assert send() == {"accepted": 0}


def test_rejects_a_reading_sent_on_another_trackers_topic():
    reading = {"device_id": "tracker1", "ts": "2026-12-07T12:00:00Z", "lat": 27.95, "lon": -82.46, "vin": MY_VIN}
    assert handler({**reading, "topic_device": "tracker2"}, None) == {"accepted": 0}
    assert database.list_vehicles() == []


def test_drops_a_bad_reading():
    assert handler({"device_id": "tracker1", "topic_device": "tracker1"}, None) == {"accepted": 0}   # no time or location
