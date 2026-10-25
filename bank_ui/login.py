"""Sign-in screen.

Authentication itself is untouched -- app/services/auth_service.authenticate()
does the bcrypt comparison, the constant-shaped failure path that defeats user
enumeration by timing, and the last_login_at stamp. This module only collects
two strings and stores the returned employee record in Streamlit's session
state, which is the direct equivalent of what the Flask layer put in its
signed session cookie.

The quick sign-in buttons are a demo convenience for the seeded data only;
they go through exactly the same authenticate() call as the form.
"""

from __future__ import annotations

import streamlit as st

from app.services import auth_service
from app.utils.errors import AppError
from bank_ui import core

DEMO_PASSWORD = "Password@123"
DEMO_ACCOUNTS = [
    ("🛡️  Admin", "admin@bmsbank.example.com"),
    ("📋  Manager", "emp0001@bmsbank.example.com"),
    ("💵  Teller", "emp0002@bmsbank.example.com"),
]


def _sign_in(email: str, password: str) -> None:
    try:
        employee = auth_service.authenticate(email.strip(), password)
    except AppError as exc:
        # One message for "no such user" and for "wrong password" --
        # telling them apart hands an attacker a list of valid accounts.
        st.error(exc.message)
    else:
        st.session_state["employee"] = employee
        st.rerun()


def render():
    core.boot()

    st.write("")
    _, hero, form, _ = st.columns([0.25, 1.1, 1, 0.25], gap="large")

    with hero:
        st.markdown(
            """
            <div class="bms-hero">
              <div class="logo">🏦</div>
              <h1>Bank Management<br>System</h1>
              <div class="sub">A complete core-banking console on MySQL 8.</div>
              <div class="bms-feature"><div class="dot">💸</div>
                <div><b>Safe money movement</b>
                <span>Every deposit, withdrawal and transfer runs through stored procedures.</span></div></div>
              <div class="bms-feature"><div class="dot">📈</div>
                <div><b>Live analytics</b>
                <span>Branch, product and customer reports with interactive charts.</span></div></div>
              <div class="bms-feature"><div class="dot">🔒</div>
                <div><b>Audit &amp; integrity</b>
                <span>Balances reconciled against the ledger, every change audited.</span></div></div>
              <div class="bms-feature"><div class="dot">👥</div>
                <div><b>Role-based access</b>
                <span>Admin, manager and teller each see what their job needs.</span></div></div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with form:
        st.markdown(
            '<div class="bms-login-title">Welcome back 👋</div>'
            '<div class="bms-login-sub">Sign in with your work account to continue.</div>',
            unsafe_allow_html=True,
        )
        with st.form("login"):
            email = st.text_input("Work email", placeholder="you@bmsbank.example.com")
            password = st.text_input("Password", type="password",
                                     placeholder="Enter your password")
            submitted = st.form_submit_button("Sign in  →", type="primary",
                                              use_container_width=True)
        if submitted:
            if not email or not password:
                st.warning("Please enter both your email and password.")
            else:
                _sign_in(email, password)

        st.markdown('<div class="bms-demo-label">Or try a demo account</div>',
                    unsafe_allow_html=True)
        columns = st.columns(len(DEMO_ACCOUNTS))
        for column, (label, demo_email) in zip(columns, DEMO_ACCOUNTS):
            with column:
                if st.button(label, key=f"demo_{demo_email}", use_container_width=True):
                    _sign_in(demo_email, DEMO_PASSWORD)

        with st.expander("Demo credentials (seeded data)"):
            st.markdown(
                "| Email | Password | Role |\n"
                "|---|---|---|\n"
                "| `admin@bmsbank.example.com` | `Password@123` | ADMIN |\n"
                "| `emp0001@bmsbank.example.com` | `Password@123` | MANAGER |\n"
                "| `emp0002@bmsbank.example.com` | `Password@123` | TELLER |\n"
            )
            st.caption(
                "All seeded employees share a password because the seed file is "
                "reproducible and public. Every hash is still a real bcrypt hash "
                "at cost 12 -- nothing is stored in plain text."
            )
