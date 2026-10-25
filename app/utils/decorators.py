"""Authentication and role checks.

Applied per route rather than globally so that every protected endpoint is
visibly protected in its own source line -- a blanket before_request hook makes
it far too easy to add an endpoint and not notice it is exposed.
"""

from __future__ import annotations

from functools import wraps

from flask import session

from app.utils.errors import AuthenticationError, AuthorizationError

# Which roles may perform which class of action. Kept as data, in one place, so
# the policy can be read without grepping the routes.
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
    """Require one of the named roles.

    Used for the operations where a mistake is expensive or irreversible:
    closing an account, changing KYC status, deleting a customer. A teller can
    move money (that is the job) but cannot change the shape of the book.
    """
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
