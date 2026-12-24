"""services/people.py against a stand-in Cognito (moto), so inviting and listing are tested without the real service."""
import boto3
import pytest
from moto import mock_aws

from app.services import people


@pytest.fixture
def pool(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    with mock_aws():
        people._cognito.cache_clear()
        cognito = boto3.client("cognito-idp")
        pool_id = cognito.create_user_pool(PoolName="test-users", UsernameAttributes=["email"])["UserPool"]["Id"]
        cognito.create_group(UserPoolId=pool_id, GroupName="admins")
        monkeypatch.setenv("USER_POOL_ID", pool_id)
        yield cognito
    people._cognito.cache_clear()


def test_invited_people_show_up_with_their_role(pool):
    driver = people.invite_person("driver@example.com")
    boss = people.invite_person("boss@example.com", admin=True)
    assert driver["status"] == "FORCE_CHANGE_PASSWORD" and driver["admin"] is False and boss["admin"] is True
    listed = {p["email"]: (p["userId"], p["admin"]) for p in people.list_people()}
    assert listed == {"driver@example.com": (driver["userId"], False), "boss@example.com": (boss["userId"], True)}


def test_inviting_the_same_email_twice_is_refused(pool):
    people.invite_person("driver@example.com")
    with pytest.raises(people.AlreadyInvited):
        people.invite_person("driver@example.com")
