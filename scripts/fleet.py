"""Shared by the scripts: the real database, and looking up a person in Cognito."""
import os
import sys
from pathlib import Path

import boto3

PROJECT = "sammy-telemetry"   # the same names Terraform gives the tables and the user pool
for table in ("telematics", "vehicles", "devices"):
    os.environ[f"{table.upper()}_TABLE"] = f"{PROJECT}-{table}"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "api"))   # reuse the API's own database code
from app.services.database import database  # noqa: E402, F401


def owner_id_for(email: str) -> str:
    """The person's Cognito user ID ("sub"), looked up by their sign-in email."""
    cognito = boto3.client("cognito-idp")
    pool_name = f"{PROJECT}-users"
    pool_ids = [pool["Id"] for page in cognito.get_paginator("list_user_pools").paginate(MaxResults=60)
                for pool in page["UserPools"] if pool["Name"] == pool_name]
    if not pool_ids:
        raise SystemExit(f"No Cognito user pool named {pool_name}")
    users = cognito.list_users(UserPoolId=pool_ids[0], Filter=f'email = "{email}"')["Users"]
    if not users:
        raise SystemExit(f"No user with the email {email}. Add them to Cognito first.")
    return next(attribute["Value"] for attribute in users[0]["Attributes"] if attribute["Name"] == "sub")
