"""Customers: search, profile, KYC, and onboarding."""

from __future__ import annotations

from datetime import date

import streamlit as st

from app.services import customer_service
from bank_ui import core, theme

PER_PAGE = 25


def render():
    theme.page_header("Customers", "Search, onboard and manage customer profiles", "👥", accent=1)
    browse, onboard = st.tabs(["Browse", "New customer"])
    with browse:
        _browse()
    with onboard:
        _create()


def _browse():
    filters = st.columns([2, 1, 1, 1])
    search = filters[0].text_input(
        "Search", placeholder="Surname, code, email or phone",
        help="Prefix match only. A leading wildcard would make idx_cust_name "
             "unusable and force a full table scan.",
    )
    status = filters[1].selectbox("Status", ["Any", "ACTIVE", "INACTIVE", "CLOSED"])
    kyc = filters[2].selectbox("KYC", ["Any", "PENDING", "VERIFIED", "REJECTED"])
    sort_by = filters[3].selectbox("Sort by", ["created", "name", "code", "id"])

    rows, total = customer_service.list_customers(
        search=search or None,
        status=None if status == "Any" else status,
        kyc_status=None if kyc == "Any" else kyc,
        sort_by=sort_by, limit=PER_PAGE, offset=0,
    )
    offset = core.paginator("customers", total, PER_PAGE)
    if offset:
        rows, total = customer_service.list_customers(
            search=search or None,
            status=None if status == "Any" else status,
            kyc_status=None if kyc == "Any" else kyc,
            sort_by=sort_by, limit=PER_PAGE, offset=offset,
        )

    st.caption(f"{total:,} matching customers")
    if not rows:
        st.info("No customers match those filters.")
        return

    frame = core.to_df(rows)
    frame["total_balance"] = [core.money(r["total_balance"]) for r in rows]
    st.dataframe(
        frame[["customer_code", "full_name", "email", "phone", "city",
               "kyc_status", "status", "account_count", "total_balance"]],
        use_container_width=True, hide_index=True,
        column_config={
            "customer_code": "Code", "full_name": "Name", "email": "Email",
            "phone": "Phone", "city": "City", "kyc_status": "KYC",
            "status": "Status", "account_count": "Accounts",
            "total_balance": "Holdings",
        },
    )

    choice = st.selectbox(
        "Open a customer", options=[r["customer_id"] for r in rows],
        format_func=lambda cid: next(
            f"{r['customer_code']} — {r['full_name']}"
            for r in rows if r["customer_id"] == cid),
        index=None, placeholder="Pick a customer from the results above",
    )
    if choice:
        _detail(choice)


def _detail(customer_id: int):
    customer = customer_service.get(customer_id)
    st.divider()
    st.markdown(f"### {customer['full_name']}  ·  `{customer['customer_code']}`")

    core.kpi_row([
        ("KYC", customer["kyc_status"], customer["status"]),
        ("Accounts", str(customer["account_count"]), None),
        ("Holdings", core.compact(customer["total_balance"]), None),
        ("Age", f"{customer['age']}", "derived, never stored"),
    ])

    profile, accounts, actions = st.tabs(["Profile", "Accounts", "Actions"])

    with profile:
        left, right = st.columns(2)
        left.write(f"**Email** {customer['email']}")
        left.write(f"**Phone** {customer['phone']}")
        left.write(f"**Date of birth** {customer['date_of_birth']}")
        left.write(f"**Gender** {customer['gender'] or '—'}")
        right.write(f"**Address** {customer['address_line1']}")
        if customer["address_line2"]:
            right.write(customer["address_line2"])
        right.write(f"{customer['city']}, {customer['state']} — {customer['pincode']}")
        right.write(f"**Customer since** {customer['created_at']:%d %b %Y}")

        with st.expander("Edit contact details"):
            with st.form(f"edit_{customer_id}"):
                cols = st.columns(2)
                data = {
                    "first_name": cols[0].text_input("First name", customer["first_name"]),
                    "last_name": cols[1].text_input("Last name", customer["last_name"]),
                    "email": cols[0].text_input("Email", customer["email"]),
                    "phone": cols[1].text_input("Phone", customer["phone"]),
                    "address_line1": st.text_input("Address line 1", customer["address_line1"]),
                    "address_line2": st.text_input("Address line 2", customer["address_line2"] or ""),
                    "city": cols[0].text_input("City", customer["city"]),
                    "state": cols[1].text_input("State", customer["state"]),
                    "pincode": st.text_input("Pincode", customer["pincode"]),
                }
                if st.form_submit_button("Save changes", type="primary"):
                    ok, _ = core.attempt(customer_service.update, customer_id,
                                         data, core.current_user())
                    if ok:
                        st.success("Saved.")
                        st.rerun()

    with accounts:
        summary = customer_service.get_summary(customer_id)
        if not summary["accounts"]:
            st.info("This customer has no accounts yet.")
        else:
            frame = core.to_df(summary["accounts"])
            for column in ("balance", "current_balance"):
                if column in frame:
                    frame[column] = [core.money(v) for v in frame[column]]
            st.dataframe(frame, use_container_width=True, hide_index=True)
        if summary["summary"]:
            st.caption(" · ".join(f"{k.replace('_', ' ')}: {v}"
                                  for k, v in summary["summary"].items()))

    with actions:
        st.markdown("**KYC status**")
        if core.require_role("MANAGER", "ADMIN"):
            new_kyc = st.radio("Set KYC to", ["PENDING", "VERIFIED", "REJECTED"],
                               index=["PENDING", "VERIFIED", "REJECTED"]
                               .index(customer["kyc_status"]),
                               horizontal=True, key=f"kyc_{customer_id}")
            if st.button("Apply KYC change", key=f"kycbtn_{customer_id}"):
                ok, _ = core.attempt(customer_service.set_kyc, customer_id,
                                     new_kyc, core.current_user())
                if ok:
                    st.success(f"KYC set to {new_kyc}. "
                               "trg_customers_after_update recorded who and when.")
                    st.rerun()

        st.divider()
        st.markdown("**Lifecycle**")
        if core.has_role("MANAGER", "ADMIN"):
            left, right = st.columns(2)
            if left.button("Deactivate customer", key=f"deact_{customer_id}"):
                ok, _ = core.attempt(customer_service.deactivate, customer_id,
                                     core.current_user())
                if ok:
                    st.success("Customer set to INACTIVE (soft delete).")
                    st.rerun()
            if core.has_role("ADMIN") and right.button(
                    "Attempt hard delete", key=f"del_{customer_id}"):
                ok, _ = core.attempt(customer_service.delete, customer_id,
                                     core.current_user())
                if ok:
                    st.success("Customer deleted.")
                else:
                    st.info(
                        "That refusal comes from MySQL, not from Python: "
                        "accounts.customer_id is ON DELETE RESTRICT, so the "
                        "database will not let a customer who holds accounts "
                        "disappear."
                    )
        else:
            core.require_role("MANAGER", "ADMIN")


def _create():
    st.caption(
        "A new customer starts at KYC = PENDING. No account can be opened until "
        "KYC is VERIFIED — that rule is policy, so it lives in the service layer, "
        "not in a CHECK constraint."
    )
    with st.form("new_customer", clear_on_submit=False):
        cols = st.columns(2)
        data = {
            "first_name": cols[0].text_input("First name *"),
            "last_name": cols[1].text_input("Last name *"),
            "date_of_birth": cols[0].date_input(
                "Date of birth *", value=date(1995, 1, 1),
                min_value=date(1906, 1, 1), max_value=date.today()),
            "gender": cols[1].selectbox("Gender", ["", "MALE", "FEMALE", "OTHER"]),
            "email": cols[0].text_input("Email *"),
            "phone": cols[1].text_input("Phone * (10 digits)"),
            "address_line1": st.text_input("Address line 1 *"),
            "address_line2": st.text_input("Address line 2"),
            "city": cols[0].text_input("City *"),
            "state": cols[1].text_input("State *"),
            "pincode": st.text_input("Pincode * (6 digits)"),
        }
        submitted = st.form_submit_button("Create customer", type="primary")

    if submitted:
        payload = {k: v for k, v in data.items() if v not in ("", None)}
        if "date_of_birth" in payload:
            payload["date_of_birth"] = str(payload["date_of_birth"])
        ok, created = core.attempt(customer_service.create, payload,
                                   core.current_user())
        if ok:
            st.success(f"Created {created['customer_code']} — {created['full_name']}. "
                       f"KYC is {created['kyc_status']}.")
