"""Shared by every API test: stand-ins for DynamoDB and Cognito, so nothing ever reaches the real AWS account."""
import os
import time

TELEMATICS, VEHICLES, DEVICES = "test-telematics", "test-vehicles", "test-devices"
# Set before the app is imported, because it reads them then. The credentials are fake on purpose.
os.environ.pop("AWS_PROFILE", None)
os.environ.update(AWS_ACCESS_KEY_ID="testing", AWS_SECRET_ACCESS_KEY="testing", AWS_SESSION_TOKEN="testing",
                  AWS_DEFAULT_REGION="us-east-1",
                  TELEMATICS_TABLE=TELEMATICS, VEHICLES_TABLE=VEHICLES, DEVICES_TABLE=DEVICES)

import boto3
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from moto import mock_aws

from app.access import sign_in
from app.services.database import database

ISSUER = "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_test"
CLIENT = "dashboard-client"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)   # stands in for Cognito's signing key


def token(groups=(), key=KEY, **changes):
    """Request headers for a signed-in person: user-1, in the given groups. Pass claims to change them."""
    claims = {"sub": "user-1", "iss": ISSUER, "token_use": "access", "client_id": CLIENT,
              "exp": int(time.time()) + 3600, "cognito:groups": list(groups), **changes}
    return {"Authorization": "Bearer " + jwt.encode(claims, key, algorithm="RS256")}


ADMIN = token(["admins"])   # an admin's headers: may see every car


@pytest.fixture(autouse=True)
def cognito(monkeypatch):
    monkeypatch.setenv("COGNITO_ISSUER", ISSUER)
    monkeypatch.setenv("COGNITO_CLIENT_IDS", CLIENT)
    monkeypatch.setattr(sign_in, "signing_key", lambda token, issuer: KEY.public_key())   # skip the JWKS download


def owner_of(vehicle_id):
    return database.get_vehicle(vehicle_id).get("owner_id")


def table(name, hash_key, range_key=None, indexes=None):
    keys = [hash_key] + ([range_key] if range_key else [])
    extra = {"GlobalSecondaryIndexes": [
        {"IndexName": index, "KeySchema": [{"AttributeName": attr, "KeyType": "HASH"}],
         "Projection": {"ProjectionType": "ALL"}} for index, attr in indexes.items()]} if indexes else {}
    boto3.client("dynamodb").create_table(
        TableName=name, BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": k, "KeyType": t} for k, t in zip(keys, ["HASH", "RANGE"])],
        AttributeDefinitions=[{"AttributeName": a, "AttributeType": "S"} for a in keys + list((indexes or {}).values())],
        **extra)


@pytest.fixture(autouse=True)
def tables():
    """Fresh, empty tables for every test, with the same keys and indexes as infra/database.tf."""
    with mock_aws():
        table(TELEMATICS, "vehicle_id", "ts")
        table(VEHICLES, "vehicle_id", indexes={"by_owner": "owner_id", "by_vin": "vin"})
        table(DEVICES, "device_id")
        yield
