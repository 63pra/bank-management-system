"""Shared plumbing for the Streamlit presentation layer.

The UI is presentation ONLY. It never opens a cursor and never contains SQL.
Every read and every write goes through app/services/*, which goes through
app/database/db.py and the stored procedures. That is exactly the boundary the
Flask layer respected (docs/architecture.md section 2) -- replacing the
presentation technology must not move a single business rule, and this file is
the proof: it imports services, never `mysql.connector`.

Colours come from a validated categorical palette (blue / orange), checked for
colour-vision-deficiency separation rather than chosen by eye.
"""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pandas as pd
import streamlit as st

# The project root is this file's grandparent: <root>/bank_ui/core.py
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.utils.errors import AppError  # noqa: E402

# --- palette -----------------------------------------------------------------
# Categorical slots 1 and 2 of a validated palette. Adjacent-pair separation:
# normal-vision dE 33.6, protan dE 24.7 -- comfortably above the 15 / 8 floors,
# so deposits and withdrawals stay distinguishable for a colour-blind reader.
BLUE = "#2a78d6"      # slot 1 -- deposits / inflow / the default single hue
ORANGE = "#eb6834"    # slot 2 -- withdrawals / outflow
AQUA = "#1baf7a"      # slot 3
GOOD = "#0ca30c"
WARN = "#fab219"
CRITICAL = "#d03b3b"
INK = "#0b0b0b"
MUTED = "#52514e"
GRID = "#e6e5e1"

CREDIT_TYPES = {"DEPOSIT", "TRANSFER_IN"}


# =============================================================================
#  Bootstrap
# =============================================================================
@st.cache_resource(show_spinner="Connecting to MySQL...")
def _pool():
    """Build the connection pool exactly once per Streamlit process.

    Streamlit re-executes the whole script on every widget interaction, so an
    uncached init_pool() would try to create a second pool named 'bank_pool'
    on every click and leak server threads. cache_resource is the right
    primitive here: one shared object for the life of the process, not one per
    session and not one per rerun.
    """
    from app.config import Config
    from app.database import db

    db.init_pool(Config)
    return Config


def boot():
    """Fail loudly and readably instead of stack-tracing into the browser."""
    try:
        return _pool()
    except RuntimeError as exc:
        st.error(f"Configuration problem: {exc}")
        st.info(
            "Copy `.env.example` to `.env` and fill in DB_USER, DB_PASSWORD "
            "and SECRET_KEY, then restart Streamlit."
        )
        st.stop()
    except Exception as exc:  # pragma: no cover -- connection failures
        st.error(f"Could not connect to MySQL: {exc}")
        st.info(
            "Check that the MySQL service is running and that DB_HOST, DB_PORT, "
            "DB_USER, DB_PASSWORD and DB_NAME in `.env` are correct."
        )
        st.stop()


# =============================================================================
#  Session / identity
# =============================================================================
def current_user() -> dict | None:
    return st.session_state.get("employee")


def has_role(*roles: str) -> bool:
    user = current_user()
    return bool(user) and user["role"] in roles


def require_role(*roles: str) -> bool:
    """Show a disabled-reason instead of the control when the role is wrong.

    Mirrors app/utils/decorators.role_required: a teller may move money -- that
    is the job -- but may not change the shape of the book (KYC, account
    status, closure, deletion).
    """
    if has_role(*roles):
        return True
    st.caption(f"Requires role: {', '.join(sorted(roles))}. "
               f"You are signed in as {current_user()['role']}.")
    return False


# =============================================================================
#  Error handling
# =============================================================================
def attempt(fn, *args, **kwargs):
    """Run a service call, turning our own AppError types into UI messages.

    ValidationError / BusinessRuleError carry a message written for a human --
    the same message the REST API would have returned in its JSON envelope --
    so there is nothing to reword here. Anything else is a real bug and is
    allowed to raise so it shows up in the console.
    """
    try:
        return True, fn(*args, **kwargs)
    except AppError as exc:
        st.error(exc.message)
        return False, None


# =============================================================================
#  Formatting
# =============================================================================
def money(value, symbol: str = "₹") -> str:
    """Indian digit grouping: 12,34,567.89 -- last three digits, then pairs."""
    if value is None:
        return "—"
    amount = Decimal(str(value)).quantize(Decimal("0.01"))
    sign = "-" if amount < 0 else ""
    whole, frac = f"{abs(amount):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"{sign}{symbol}{whole}.{frac}"


def compact(value, symbol: str = "₹") -> str:
    """Crore / lakh short form for headline tiles."""
    if value is None:
        return "—"
    amount = Decimal(str(value))
    absolute = abs(amount)
    if absolute >= 10_000_000:
        return f"{symbol}{amount / Decimal(10_000_000):.2f} Cr"
    if absolute >= 100_000:
        return f"{symbol}{amount / Decimal(100_000):.2f} L"
    return money(amount, symbol)


def to_df(rows) -> pd.DataFrame:
    """DataFrame with Decimals coerced to float.

    Decimal is right for money in the database and in the service layer -- it
    is exact base-10 and never loses a paisa. It is wrong for a plotting
    library, which needs a numeric dtype. The conversion happens here, at the
    edge, and only for display; nothing is ever written back from a float.
    """
    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame
    for column in frame.columns:
        if frame[column].map(lambda x: isinstance(x, Decimal)).any():
            frame[column] = frame[column].astype(float)
    return frame


def style_chart(chart):
    """Recessive axes and grid, muted labels, no chart border."""
    return (
        chart
        .configure_view(strokeWidth=0)
        .configure_axis(
            grid=True, gridColor=GRID, gridOpacity=1, domain=False,
            tickColor=GRID, labelColor=MUTED, titleColor=MUTED,
            labelFontSize=11, titleFontSize=11, titleFontWeight="normal",
        )
        .configure_legend(
            labelColor=MUTED, titleColor=MUTED, labelFontSize=11,
            titleFontSize=11, titleFontWeight="normal", orient="top",
            direction="horizontal", offset=8,
        )
    )


def kpi_row(tiles: list[tuple[str, str, str | None]]):
    """A row of stat tiles. Each tile is (label, value, caption-or-None)."""
    from bank_ui import theme

    start = st.session_state.get("_bms_accent", 0)
    st.session_state["_bms_accent"] = start + len(tiles)
    columns = st.columns(len(tiles))
    for offset, (column, (label, value, caption)) in enumerate(zip(columns, tiles)):
        with column:
            theme.stat_card(label, value, caption, start + offset)


def paginator(key: str, total: int, per_page: int) -> int:
    """Returns the OFFSET for the chosen page. Pagination is done in SQL
    (LIMIT/OFFSET in the service layer), never by fetching everything and
    slicing in Python -- 56,000 ledger rows would not fit in a browser."""
    pages = max(1, -(-total // per_page))
    page = st.number_input(
        f"Page (1-{pages})", min_value=1, max_value=pages, value=1, step=1,
        key=f"page_{key}",
    )
    return (int(page) - 1) * per_page
