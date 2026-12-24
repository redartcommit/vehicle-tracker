"""The people who can sign in: the Cognito user pool, as the admin console needs it.

Passwords never pass through here. Cognito emails a temporary one and has the person choose their own at first sign-in.
"""
import os
from functools import lru_cache

import boto3

ADMIN_GROUP = "admins"   # its members see every vehicle


class AlreadyInvited(Exception):
    """Someone with that email is already in the user pool."""


@lru_cache
def _cognito():
    return boto3.client("cognito-idp")


def _user_pool_id() -> str:
    return os.environ["USER_POOL_ID"]


def _attributes(user: dict) -> dict[str, str]:
    return {attribute["Name"]: attribute["Value"] for attribute in user.get("Attributes", [])}


def _list_users(operation: str, **request) -> list[dict]:
    pages = _cognito().get_paginator(operation).paginate(UserPoolId=_user_pool_id(), **request)
    return [user for page in pages for user in page["Users"]]


def _person(user: dict, is_admin: bool) -> dict:
    attributes = _attributes(user)
    created_at = user.get("UserCreateDate")
    return {
        "userId": attributes.get("sub"),   # the permanent ID vehicles are owned by
        "email": attributes.get("email"),
        "admin": is_admin,
        "status": user.get("UserStatus"),   # FORCE_CHANGE_PASSWORD until they first sign in, then CONFIRMED
        "enabled": user.get("Enabled", True),
        "createdAt": created_at.isoformat() if created_at else None,
    }


def list_people() -> list[dict]:
    """Every person in the pool, oldest first, each marked admin or not."""
    admin_usernames = {user["Username"] for user in _list_users("list_users_in_group", GroupName=ADMIN_GROUP)}
    people = [_person(user, is_admin=user["Username"] in admin_usernames) for user in _list_users("list_users")]
    return sorted(people, key=lambda person: person["createdAt"] or "")


def invite_person(email: str, admin: bool = False) -> dict:
    """Add a person. The email counts as verified because an admin vouched for it."""
    cognito = _cognito()
    try:
        user = cognito.admin_create_user(
            UserPoolId=_user_pool_id(),
            Username=email,
            DesiredDeliveryMediums=["EMAIL"],
            UserAttributes=[{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"}],
        )["User"]
    except cognito.exceptions.UsernameExistsException as error:
        raise AlreadyInvited(email) from error
    if admin:
        cognito.admin_add_user_to_group(UserPoolId=_user_pool_id(), Username=user["Username"], GroupName=ADMIN_GROUP)
    return _person(user, is_admin=admin)
