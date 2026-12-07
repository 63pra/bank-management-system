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
    code = "VALIDATION_ERROR"
    status = 400


class AuthenticationError(AppError):
    code = "UNAUTHENTICATED"
    status = 401


class AuthorizationError(AppError):
    code = "FORBIDDEN"
    status = 403


class NotFoundError(AppError):
    code = "NOT_FOUND"
    status = 404


class BusinessRuleError(AppError):
    code = "BUSINESS_RULE_VIOLATION"
    status = 409


class DatabaseError(AppError):
    code = "INTERNAL_ERROR"
    status = 500
