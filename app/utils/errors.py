"""Application error types, each mapping to exactly one HTTP status.

Routes never build error responses by hand -- they raise one of these and the
handler registered in app/__init__.py turns it into JSON. That way a new
endpoint cannot accidentally invent a different error shape.
"""

from __future__ import annotations


class AppError(Exception):
    code = "ERROR"
    status = 500

    def __init__(self, message: str, field: str | None = None):
        super().__init__(message)
        self.message = message
        self.field = field

    def to_dict(self) -> dict:
        body = {"error": self.code, "message": self.message}
        if self.field:
            body["field"] = self.field
        return body


class ValidationError(AppError):
    """The request itself is malformed or out of range."""
    code = "VALIDATION_ERROR"
    status = 400


class AuthenticationError(AppError):
    """Not logged in, or bad credentials."""
    code = "UNAUTHENTICATED"
    status = 401


class AuthorizationError(AppError):
    """Logged in, but this role may not do that."""
    code = "FORBIDDEN"
    status = 403


class NotFoundError(AppError):
    code = "NOT_FOUND"
    status = 404


class BusinessRuleError(AppError):
    """The request is well-formed but the bank's rules forbid it:
    insufficient funds, frozen account, duplicate email, daily limit."""
    code = "BUSINESS_RULE_VIOLATION"
    status = 409


class DatabaseError(AppError):
    """Something went wrong that the client cannot fix. The detail is logged;
    the client gets a generic message, because error text is an information
    leak (table names, column names, query shapes)."""
    code = "INTERNAL_ERROR"
    status = 500
