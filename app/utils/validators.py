"""Input validation.

These run BEFORE the database sees anything. The database has its own CHECK
constraints for the same rules -- that duplication is deliberate (see
docs/architecture.md §2): Python produces the readable error message, MySQL
produces the guarantee. Neither is redundant.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from app.utils.errors import ValidationError

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^[0-9]{10}$")
PINCODE_RE = re.compile(r"^[1-9][0-9]{5}$")
IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")

MAX_TXN_AMOUNT = Decimal("10000000.00")     # 1 crore, matches sp_deposit's ceiling


def require(data: dict, field: str) -> object:
    if data is None or field not in data or data[field] in (None, ""):
        raise ValidationError(f"'{field}' is required.", field=field)
    return data[field]


def as_amount(value, field: str = "amount") -> Decimal:
    """Parse money.

    str(value) before Decimal() is not decoration: Decimal(0.1) built from a
    float carries the float's binary error (0.1000000000000000055511151231...),
    and rounding that to 2 places can land a paisa off. Going through the string
    keeps it exact.
    """
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(f"'{field}' must be a number.", field=field)

    if amount <= 0:
        raise ValidationError(f"'{field}' must be greater than zero.", field=field)
    if amount > MAX_TXN_AMOUNT:
        raise ValidationError(
            f"'{field}' exceeds the maximum single-transaction limit of "
            f"{MAX_TXN_AMOUNT:,.2f}.", field=field)
    return amount


def as_int(value, field: str, minimum: int = 1) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ValidationError(f"'{field}' must be an integer.", field=field)
    if n < minimum:
        raise ValidationError(f"'{field}' must be at least {minimum}.", field=field)
    return n


def as_email(value, field: str = "email") -> str:
    value = str(value).strip().lower()
    if not EMAIL_RE.match(value) or len(value) > 120:
        raise ValidationError("Enter a valid email address.", field=field)
    return value


def as_phone(value, field: str = "phone") -> str:
    value = re.sub(r"[\s\-()]", "", str(value))
    if value.startswith("+91"):
        value = value[3:]
    if not PHONE_RE.match(value):
        raise ValidationError("Phone must be 10 digits.", field=field)
    return value


def as_pincode(value, field: str = "pincode") -> str:
    value = str(value).strip()
    if not PINCODE_RE.match(value):
        raise ValidationError("Pincode must be 6 digits and not start with 0.",
                              field=field)
    return value


def as_ifsc(value, field: str = "ifsc") -> str:
    value = str(value).strip().upper()
    if not IFSC_RE.match(value):
        raise ValidationError("IFSC must look like ABCD0123456.", field=field)
    return value


def as_date(value, field: str) -> date:
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").date()
    except ValueError:
        raise ValidationError(f"'{field}' must be a date as YYYY-MM-DD.", field=field)


def as_dob(value, field: str = "date_of_birth") -> date:
    """Full age rule lives here, not in a CHECK constraint.

    MySQL rejects CHECK (date_of_birth <= CURDATE() - INTERVAL 18 YEAR) because
    CHECK expressions must be deterministic and CURDATE() is not. The schema
    therefore carries a fixed cut-off date as a backstop, and the real
    "18 years old as of today" rule is enforced right here.
    """
    dob = as_date(value, field)
    today = date.today()
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    if age < 18:
        raise ValidationError("Customer must be at least 18 years old.", field=field)
    if age > 120:
        raise ValidationError("Please check the date of birth.", field=field)
    return dob


def as_choice(value, allowed: set[str], field: str) -> str:
    value = str(value).strip().upper()
    if value not in allowed:
        raise ValidationError(
            f"'{field}' must be one of: {', '.join(sorted(allowed))}.", field=field)
    return value


# =============================================================================
#  Sort/order allow-list.
#
#  A column name cannot be a query parameter -- identifiers cannot be bound as
#  placeholders, so a dynamic ORDER BY has to be string-built. The ONLY safe way
#  to do that is to check the client's value against a hard-coded set and
#  interpolate the *matched constant*, never the client's own string. This is
#  the one place in the codebase where SQL is assembled from a variable, and it
#  is why it is a single function rather than scattered.
# =============================================================================
def safe_sort(value: str | None, allowed: dict[str, str], default: str) -> str:
    if not value:
        return allowed[default]
    key = str(value).strip().lower()
    if key not in allowed:
        raise ValidationError(
            f"Cannot sort by '{value}'. Allowed: {', '.join(sorted(allowed))}.",
            field="sort_by")
    return allowed[key]


def safe_direction(value: str | None) -> str:
    return "ASC" if str(value or "desc").strip().lower() == "asc" else "DESC"


def as_pagination(args) -> tuple[int, int]:
    limit = min(max(as_int(args.get("limit", 25), "limit", minimum=1), 1), 200)
    page = max(as_int(args.get("page", 1), "page", minimum=1), 1)
    return limit, (page - 1) * limit
