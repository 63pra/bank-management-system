"""Accounts: search, balance, statement, lifecycle, and opening."""

from __future__ import annotations

from datetime import date, timedelta

import streamlit as st

from app.services import account_service, customer_service, transaction_service
from bank_ui import core, theme

PER_PAGE = 25


def render():
    theme.page_header("Accounts", "Browse accounts, read statements and open new ones", "🏦", accent=5)
    browse, open_new = st.tabs(["Browse", "Open account"])
    with browse:
        _browse()
    with open_new:
        _open()


def _browse():
    filters = st.columns([2, 1, 1, 1])
    search = filters[0].text_input("Search", placeholder="Account number, name or customer code")
    status = filters[1].selectbox("Status", ["Any", "ACTIVE", "FROZEN", "DORMANT", "CLOSED"])
    acct_type = filters[2].selectbox("Product", ["Any", "SAVINGS", "CURRENT", "SALARY"])
    sort_by = filters[3].selectbox("Sort by", ["opened", "balance", "number", "name"])

    def fetch(offset):
        return account_service.list_accounts(
            search=search or None,
            status=None if status == "Any" else status,
            account_type=None if acct_type == "Any" else acct_type,
            sort_by=sort_by, limit=PER_PAGE, offset=offset,
        )

    rows, total = fetch(0)
    offset = core.paginator("accounts", total, PER_PAGE)
    if offset:
        rows, total = fetch(offset)

    st.caption(f"{total:,} matching accounts")
    if not rows:
        st.info("No accounts match those filters.")
        return

    frame = core.to_df(rows)
    frame["current_balance"] = [core.money(r["current_balance"]) for r in rows]
    st.dataframe(
        frame[["account_number", "customer_name", "account_type", "branch_name",
               "current_balance", "account_status", "opened_date"]],
        use_container_width=True, hide_index=True,
        column_config={
            "account_number": "Account", "customer_name": "Customer",
            "account_type": "Product", "branch_name": "Branch",
            "current_balance": "Balance", "account_status": "Status",
            "opened_date": st.column_config.DateColumn("Opened", format="DD MMM YYYY"),
        },
    )

    choice = st.selectbox(
        "Open an account", options=[r["account_id"] for r in rows],
        format_func=lambda aid: next(
            f"{r['account_number']} — {r['customer_name']} ({r['account_type']})"
            for r in rows if r["account_id"] == aid),
        index=None, placeholder="Pick an account from the results above",
    )
    if choice:
        detail(choice)


def detail(account_id: int):
    account = account_service.get(account_id)
    st.divider()
    st.markdown(f"### `{account['account_number']}`  ·  {account['customer_name']}")

    core.kpi_row([
        ("Balance", core.money(account["current_balance"]), account["account_status"]),
        ("Above minimum", core.money(account["balance_above_minimum"]),
         f"floor {core.money(account['min_balance'])}"),
        ("Product", account["account_type_name"],
         f"{float(account['interest_rate']) * 100:.2f}% p.a."),
        ("Branch", account["branch_name"], account["ifsc_code"]),
    ])

    statement, lifecycle = st.tabs(["Statement", "Lifecycle"])
    with statement:
        _statement(account_id)
    with lifecycle:
        _lifecycle(account)


def _statement(account_id: int):
    cols = st.columns([1, 1, 1, 1])
    txn_type = cols[0].selectbox(
        "Type", ["Any", "DEPOSIT", "WITHDRAWAL", "TRANSFER_IN", "TRANSFER_OUT"],
        key=f"sttype_{account_id}")
    date_from = cols[1].date_input("From", value=date.today() - timedelta(days=365),
                                   key=f"stfrom_{account_id}")
    date_to = cols[2].date_input("To", value=date.today(), key=f"stto_{account_id}")
    sort_dir = cols[3].selectbox("Order", ["Newest first", "Oldest first"],
                                 key=f"stdir_{account_id}")

    def fetch(offset):
        return transaction_service.history(
            account_id,
            txn_type=None if txn_type == "Any" else txn_type,
            date_from=date_from, date_to=date_to,
            direction="desc" if sort_dir == "Newest first" else "asc",
            limit=PER_PAGE, offset=offset,
        )

    rows, total = fetch(0)
    offset = core.paginator(f"stmt_{account_id}", total, PER_PAGE)
    if offset:
        rows, total = fetch(offset)

    st.caption(
        f"{total:,} ledger rows in range. The date filter is a half-open range "
        "on txn_date, not DATE(txn_date) — wrapping the column in a function "
        "would throw away idx_txn_account_date."
    )
    if not rows:
        st.info("No transactions in that range.")
        return

    frame = core.to_df(rows)
    frame["amount"] = [core.money(r["amount"]) for r in rows]
    frame["balance_after"] = [core.money(r["balance_after"]) for r in rows]
    st.dataframe(
        frame[["txn_date", "reference_no", "txn_type", "direction", "amount",
               "balance_after", "channel", "counterparty_account_number",
               "description"]],
        use_container_width=True, hide_index=True,
        column_config={
            "txn_date": st.column_config.DatetimeColumn("When", format="DD MMM YYYY HH:mm"),
            "reference_no": "Reference", "txn_type": "Type",
            "direction": "Dr/Cr", "amount": "Amount",
            "balance_after": "Balance after", "channel": "Channel",
            "counterparty_account_number": "Counterparty",
            "description": "Description",
        },
    )

    csv = core.to_df(rows).to_csv(index=False).encode("utf-8")
    st.download_button("Download this page as CSV", csv,
                       file_name=f"statement_{account_id}.csv", mime="text/csv",
                       key=f"dl_{account_id}")


def _lifecycle(account):
    account_id = account["account_id"]
    st.write(f"Current status: **{account['account_status']}**")

    if not core.require_role("MANAGER", "ADMIN"):
        return

    left, right = st.columns(2)
    with left:
        new_status = st.radio("Set status", ["ACTIVE", "FROZEN", "DORMANT"],
                              horizontal=True, key=f"status_{account_id}")
        if st.button("Apply status", key=f"statusbtn_{account_id}"):
            ok, _ = core.attempt(account_service.set_status, account_id,
                                 new_status, core.current_user())
            if ok:
                st.success(f"Status set to {new_status}. "
                           "trg_accounts_after_update logged the change.")
                st.rerun()
    with right:
        st.caption(
            "Closing runs sp_close_account, which refuses a non-zero balance "
            "(errno 5007). Withdraw the remaining funds first."
        )
        if st.button("Close account", key=f"close_{account_id}"):
            ok, _ = core.attempt(account_service.close, account_id,
                                 core.current_user())
            if ok:
                st.success("Account closed. History is retained — the ledger is "
                           "never deleted.")
                st.rerun()


def _open():
    st.caption(
        "KYC must be VERIFIED before an account can be opened, and the opening "
        "deposit goes through sp_deposit rather than being written straight into "
        "accounts.balance — so it appears in the ledger like any other credit "
        "and the balance still reconciles."
    )

    verified, _ = customer_service.list_customers(
        kyc_status="VERIFIED", status="ACTIVE", sort_by="name",
        direction="asc", limit=200, offset=0)
    if not verified:
        st.warning("No KYC-verified active customers to open an account for.")
        return

    branches = account_service.branches()
    types = account_service.account_types()

    with st.form("open_account"):
        customer_id = st.selectbox(
            "Customer", options=[c["customer_id"] for c in verified],
            format_func=lambda cid: next(
                f"{c['customer_code']} — {c['full_name']}"
                for c in verified if c["customer_id"] == cid))
        cols = st.columns(2)
        branch_id = cols[0].selectbox(
            "Branch", options=[b["branch_id"] for b in branches],
            format_func=lambda bid: next(
                f"{b['branch_name']} ({b['branch_code']})"
                for b in branches if b["branch_id"] == bid))
        type_code = cols[1].selectbox(
            "Product", options=[t["type_code"] for t in types],
            format_func=lambda tc: next(
                f"{t['type_name']} — min {core.money(t['min_balance'])}"
                for t in types if t["type_code"] == tc))
        initial = st.number_input("Opening deposit", min_value=0.0,
                                  value=5000.0, step=500.0, format="%.2f")
        submitted = st.form_submit_button("Open account", type="primary")

    if submitted:
        ok, created = core.attempt(account_service.create, {
            "customer_id": customer_id, "branch_id": branch_id,
            "account_type": type_code,
            "initial_deposit": initial if initial > 0 else None,
        }, core.current_user())
        if ok:
            st.success(
                f"Opened {created['account_number']} for {created['customer_name']} "
                f"with a balance of {core.money(created['current_balance'])}.")
