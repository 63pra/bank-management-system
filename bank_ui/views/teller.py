"""Teller desk: deposit, withdraw, transfer.

Every button on this page ends in a single CALL. The validate-lock-update-append
sequence lives in database/04_procedures.sql, inside one InnoDB transaction with
an EXIT HANDLER that rolls the whole thing back on any error. Nothing here can
half-perform a transfer, because nothing here is doing the steps.
"""

from __future__ import annotations

import streamlit as st

from app.services import account_service, transaction_service
from bank_ui import core, theme

CHANNELS = ["BRANCH", "ATM", "ONLINE", "UPI"]


@st.cache_data(ttl=60, show_spinner=False)
def _pickable():
    """Account numbers for the picker, refreshed at most once a minute.

    Only the identifying columns are cached -- never a balance. The live
    balance is re-read on every selection, because a cached balance is a
    balance that can be wrong at exactly the moment it matters.
    """
    rows, _ = account_service.list_accounts(
        status="ACTIVE", sort_by="number", direction="asc",
        limit=5000, offset=0)
    return [(r["account_id"], r["account_number"], r["customer_name"],
             r["account_type"]) for r in rows]


def render():
    theme.page_header("Teller desk", "Deposits, withdrawals and transfers between accounts", "💸", accent=2)
    st.caption(
        "Signed in as "
        f"**{core.current_user()['full_name']}** ({core.current_user()['role']}). "
        "Your employee code is set as @app_user on the same connection that runs "
        "the procedure, so the audit triggers attribute every change to you."
    )

    deposit, withdraw, transfer = st.tabs(["Deposit", "Withdrawal", "Transfer"])
    with deposit:
        _single("deposit")
    with withdraw:
        _single("withdraw")
    with transfer:
        _transfer()


def _lookup(key: str, label: str = "Account"):
    """Pick an active account, then re-read it live.

    A searchable selectbox rather than a free-text box on purpose: typing into
    a text input only commits on Enter or blur, so the first click on the
    submit button was being spent committing the box instead of posting the
    transaction. A selectbox commits on selection, which makes the balance
    panel appear immediately and the submit button work first time. Typing
    digits filters the list, so it is no slower for someone who knows the
    number.
    """
    options = _pickable()
    account_id = st.selectbox(
        label, options=[o[0] for o in options],
        format_func=lambda aid: next(
            f"{o[1]} — {o[2]} ({o[3]})" for o in options if o[0] == aid),
        index=None, key=f"pick_{key}",
        placeholder="Type an account number or customer name",
    )
    if account_id is None:
        return None

    account = account_service.get(account_id)

    st.info(
        f"**{account['customer_name']}** · {account['account_type']} · "
        f"{account['branch_name']}  \n"
        f"Balance **{core.money(account['current_balance'])}** · "
        f"status **{account['account_status']}** · "
        f"minimum {core.money(account['min_balance'])}"
    )
    return account


def _single(kind: str):
    account = _lookup(kind)

    with st.form(f"form_{kind}"):
        cols = st.columns([2, 1])
        amount = cols[0].number_input("Amount", min_value=0.01, value=1000.0,
                                      step=100.0, format="%.2f")
        channel = cols[1].selectbox("Channel", CHANNELS)
        description = st.text_input("Description (optional)")
        submitted = st.form_submit_button(
            "Post deposit" if kind == "deposit" else "Post withdrawal",
            type="primary", disabled=account is None)

    if kind == "withdraw":
        st.caption(
            "sp_withdraw enforces two rules a deposit does not: the resulting "
            "balance must clear the product's minimum, and today's withdrawals "
            "plus this one must stay under the daily limit. "
            "CHECK (balance >= 0) sits behind both as the backstop."
        )

    if submitted and account:
        service = (transaction_service.deposit if kind == "deposit"
                   else transaction_service.withdraw)
        ok, result = core.attempt(
            service, account["account_id"], amount, channel,
            description or None, core.current_user())
        if ok:
            st.success(
                f"{result['txn_type']} of {core.money(result['amount'])} posted.  \n"
                f"Reference **{result['reference_no']}** · "
                f"new balance **{core.money(result['balance_after'])}**")
            st.balloons()


def _transfer():
    left, right = st.columns(2)
    with left:
        st.markdown("**From**")
        source = _lookup("from", "Source account number")
    with right:
        st.markdown("**To**")
        target = _lookup("to", "Destination account number")

    with st.form("form_transfer"):
        amount = st.number_input("Amount", min_value=0.01, value=1000.0,
                                 step=100.0, format="%.2f")
        description = st.text_input("Description (optional)")
        submitted = st.form_submit_button(
            "Transfer funds", type="primary",
            disabled=source is None or target is None)

    st.caption(
        "One CALL, five writes, one transaction: the transfers parent row, both "
        "balance updates, and both ledger legs. Row locks are taken with "
        "SELECT ... FOR UPDATE in ascending account_id order, so A→B and B→A "
        "running at the same moment cannot deadlock each other."
    )

    if submitted and source and target:
        ok, result = core.attempt(
            transaction_service.transfer, source["account_id"],
            target["account_id"], amount, description or None,
            core.current_user())
        if ok:
            st.success(
                f"Transferred {core.money(result['amount'])}.  \n"
                f"Reference **{result['transfer_ref']}**  \n"
                f"Source balance **{core.money(result['from_balance'])}** · "
                f"destination balance **{core.money(result['to_balance'])}**")
            st.balloons()
