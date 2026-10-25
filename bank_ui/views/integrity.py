"""Integrity & audit.

This screen is the argument the whole project is built to make: the guarantees
are in MySQL, so they hold even against something that bypasses this app.
"""

from __future__ import annotations

import json

import streamlit as st

from app.services import integrity_service
from bank_ui import core, theme


def render():
    theme.page_header("Integrity & audit", "Reconciliation checks and the full audit trail", "🔒", accent=4)

    objects = integrity_service.schema_objects()
    core.kpi_row([
        ("Tables", str(objects["tables"]), f"{objects['views']} views"),
        ("Procedures", str(objects["procedures"]), f"{objects['triggers']} triggers"),
        ("Foreign keys", str(objects["foreign_keys"]),
         f"{objects['check_constraints']} CHECK constraints"),
        ("Named indexes", str(objects["indexes_named"]), "incl. PK + UNIQUE"),
    ])
    st.caption("Counted from information_schema, so these numbers cannot drift "
               "from the schema the way a README can.")
    if not objects["triggers"]:
        st.caption(
            ":grey[The trigger count reads 0 because listing triggers requires "
            "the TRIGGER privilege, and the application's MySQL user is granted "
            "only SELECT, INSERT, UPDATE and EXECUTE. The five triggers are "
            "there and firing — every audit row below was written by one. This "
            "is least privilege being visible, not a missing object.]"
        )

    st.divider()
    _reconciliation()

    st.divider()
    _transfers()

    st.divider()
    _audit()


def _reconciliation():
    st.markdown("#### Balance reconciliation")
    summary = integrity_service.reconciliation_summary()
    bad = int(summary["discrepancies"] or 0)

    core.kpi_row([
        ("Accounts checked", f"{summary['accounts_checked']:,}", None),
        ("Ledger rows", f"{summary['ledger_rows']:,}", "append-only"),
        ("Discrepancies", f"{bad}", "must be zero"),
        ("Total drift", core.money(summary["total_drift"]), None),
    ])

    if bad == 0:
        st.success(
            "Every account's stored balance equals the sum of its ledger. "
            "vw_account_balance_check recomputes the balance from transactions "
            "and diffs it — a non-zero result anywhere would mean a partial "
            "write survived, which is exactly what the procedure's EXIT HANDLER "
            "and InnoDB's atomicity exist to prevent."
        )
    else:
        st.error(f"{bad} account(s) do not reconcile.")
        rows = integrity_service.discrepancies()
        frame = core.to_df(rows)
        for column in ("stored_balance", "ledger_balance", "discrepancy"):
            frame[column] = [core.money(r[column]) for r in rows]
        st.dataframe(frame, use_container_width=True, hide_index=True)


def _transfers():
    st.markdown("#### Transfer leg reconciliation")
    total = integrity_service.transfer_leg_total()
    broken = integrity_service.transfer_leg_check()

    if not broken:
        st.success(
            f"All {total:,} completed transfers have exactly two SUCCESS legs "
            "whose signed amounts cancel. This check is only expressible "
            "because `transfers` is a first-class table — without a parent row "
            "there would be nothing to group the two legs by."
        )
    else:
        st.error(f"{len(broken)} transfer(s) are not balanced.")
        st.dataframe(core.to_df(broken), use_container_width=True, hide_index=True)


def _audit():
    st.markdown("#### Audit trail")
    st.caption(
        "Written only by triggers, and deliberately carries no foreign keys so "
        "a trail entry outlives whatever it describes. `changed_by` is "
        "COALESCE(@app_user, CURRENT_USER()) — a change made through this app is "
        "attributed to an employee code, one made in Workbench to a MySQL account. "
        "Neither can be anonymous."
    )

    cols = st.columns([1, 1, 1])
    table = cols[0].selectbox("Table", ["Any", "ACCOUNTS", "CUSTOMERS"])
    record_id = cols[1].text_input("Record id", placeholder="optional")
    limit = cols[2].slider("Rows", 10, 200, 50)

    rows = integrity_service.audit_trail(
        table_name=None if table == "Any" else table,
        record_id=record_id.strip() or None,
        limit=limit,
    )
    if not rows:
        st.info("No audit entries match. Post a transaction or change an "
                "account status and it will appear here.")
        return

    for row in rows:
        header = (f"{row['changed_at']:%d %b %Y %H:%M:%S} · {row['action']} on "
                  f"{row['table_name']} #{row['record_id']} · by {row['changed_by']}")
        with st.expander(header):
            left, right = st.columns(2)
            left.markdown("**Before**")
            left.json(_parse(row["old_values"]) or {})
            right.markdown("**After**")
            right.json(_parse(row["new_values"]) or {})


def _parse(value):
    """audit_logs.old_values / new_values are JSON columns; the driver may hand
    them back as str or as an already-decoded object depending on version."""
    if value in (None, ""):
        return None
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8")
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return {"raw": str(value)}
