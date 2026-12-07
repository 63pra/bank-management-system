from __future__ import annotations

from functools import wraps

from flask import session

from app.utils.errors import AuthenticationError, AuthorizationError

ROLE_RANK = {"TELLER": 1, "MANAGER": 2, "ADMIN": 3}


def current_user() -> dict | None:
    if "employee_id" not in session:
        return None
    return {
        "employee_id": session["employee_id"],
        "employee_code": session.get("employee_code"),
        "full_name": session.get("full_name"),
        "role": session.get("role"),
        "branch_id": session.get("branch_id"),
    }


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if current_user() is None:
            raise AuthenticationError("Sign in to continue.")
        return fn(*args, **kwargs)
    return wrapper


def role_required(*roles: str):
    allowed = set(roles)

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if user is None:
                raise AuthenticationError("Sign in to continue.")
            if user["role"] not in allowed:
                raise AuthorizationError(
                    f"This action requires one of: {', '.join(sorted(allowed))}."
                )
            return fn(*args, **kwargs)
        return wrapper
    return decorator
