"""The people who can sign in: the Cognito user pool, as the admin console needs it.

Only the admin Lambda uses this. Passwords never pass through here: Cognito emails a temporary one
and makes the person choose their own at first sign-in.
"""
import os
from functools import lru_cache

import boto3

ADMINS = "admins"   # the Cognito group whose members see every vehicle


class AlreadyInvited(Exception):
    """Someone with that email is already in the user pool."""


@lru_cache
def _cognito():
    return boto3.client("cognito-idp")


def _pool() -> str:
    return os.environ["USER_POOL_ID"]


def _person(user: dict, admins: set[str]) -> dict:
    facts = {a["Name"]: a["Value"] for a in user.get("Attributes", [])}
    return {
        "userId": facts.get("sub"),          # the permanent ID vehicles are owned by
        "email": facts.get("email"),
        "admin": facts.get("sub") in admins,
        "status": user.get("UserStatus"),    # FORCE_CHANGE_PASSWORD until they first sign in, then CONFIRMED
        "enabled": user.get("Enabled", True),
        "createdAt": user["UserCreateDate"].isoformat() if user.get("UserCreateDate") else None,
    }


def _subs(users: list[dict]) -> set[str]:
    return {a["Value"] for user in users for a in user.get("Attributes", []) if a["Name"] == "sub"}


def everyone() -> list[dict]:
    """Every person in the pool, oldest first, each marked admin or not."""
    cognito = _cognito()
    admins = _subs([u for page in cognito.get_paginator("list_users_in_group").paginate(UserPoolId=_pool(), GroupName=ADMINS)
                    for u in page["Users"]])
    users = [u for page in cognito.get_paginator("list_users").paginate(UserPoolId=_pool()) for u in page["Users"]]
    return sorted((_person(u, admins) for u in users), key=lambda p: p["createdAt"] or "")


def invite(email: str, admin: bool = False) -> dict:
    """Add a person. Cognito emails them a temporary password; the email counts as verified because an admin vouched for it."""
    cognito = _cognito()
    try:
        user = cognito.admin_create_user(
            UserPoolId=_pool(), Username=email, DesiredDeliveryMediums=["EMAIL"],
            UserAttributes=[{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"}])["User"]
    except cognito.exceptions.UsernameExistsException as e:
        raise AlreadyInvited(email) from e
    if admin:
        cognito.admin_add_user_to_group(UserPoolId=_pool(), Username=user["Username"], GroupName=ADMINS)
    return _person(user, _subs([user]) if admin else set())