"""Shared by the scripts: the fleet's tables, and looking up a person in Cognito."""
import sys
from pathlib import Path

import boto3

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "api"))   # reuse the API's own store code
from app.dynamo_store import DynamoStore  # noqa: E402

PROJECT = "sammy-telemetry"   # the same names Terraform gives the tables and the user pool


def store() -> DynamoStore:
    return DynamoStore(f"{PROJECT}-telematics", f"{PROJECT}-vehicles", f"{PROJECT}-devices")


def owner_id_for(email: str) -> str:
    """The person's Cognito user ID ("sub"), looked up by their sign-in email."""
    cognito = boto3.client("cognito-idp")
    pools = [p for page in cognito.get_paginator("list_user_pools").paginate(MaxResults=60)
             for p in page["UserPools"] if p["Name"] == f"{PROJECT}-users"]
    if not pools:
        raise SystemExit(f"No Cognito user pool named {PROJECT}-users")
    users = cognito.list_users(UserPoolId=pools[0]["Id"], Filter=f'email = "{email}"')["Users"]
    if not users:
        raise SystemExit(f"No user with the email {email}. Add them to Cognito first.")
    return next(a["Value"] for a in users[0]["Attributes"] if a["Name"] == "sub")