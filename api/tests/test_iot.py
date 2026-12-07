from app import main
from app.iot import handler


def reading(**extra):
    return {"device_id": "car1", "ts": "2026-12-07T12:00:00Z", "lat": 27.95, "lon": -82.46, **extra}


def setup_function():
    main.store.reset()


def test_saves_a_reading_from_its_own_topic():
    assert handler({**reading(speed_mph=30), "topic_device": "car1"}, None) == {"accepted": 1}
    assert main.store.latest("car1").speed_mph == 30


def test_rejects_a_reading_for_another_car():
    assert handler({**reading(), "topic_device": "car2"}, None) == {"accepted": 0}
    assert main.store.latest("car1") is None


def test_drops_a_bad_reading():
    assert handler({"device_id": "car1", "topic_device": "car1"}, None) == {"accepted": 0}   # no time or location