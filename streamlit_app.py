#!/usr/bin/env python3
"""Bank Management System — Streamlit front end.

Run with:  streamlit run streamlit_app.py

This replaces the Flask presentation layer. Nothing below the presentation layer
changed: app/services/* and app/database/db.py are imported unmodified, and every
money movement still goes through the stored procedures in
database/04_procedures.sql. That is the point of having drawn the boundary where
docs/architecture.md draws it — the UI is swappable, the rules are not.
"""

from __future__ import annotations

import streamlit as st

st.set_page_config(
    page_title="Bank Management System",
    page_icon="🏦",
    layout="wide",
    initial_sidebar_state="expanded",
)

from bank_ui import core, login, theme               # noqa: E402
from bank_ui.views import (                          # noqa: E402
    accounts, customers, dashboard, integrity, reports, teller,
)

# (label, icon, render function, roles allowed or None for everyone)
PAGES = [
    ("Dashboard", "📊", dashboard.render, None),
    ("Teller desk", "💸", teller.render, None),
    ("Customers", "👥", customers.render, None),
    ("Accounts", "🏦", accounts.render, None),
    ("Reports", "📈", reports.render, None),
    ("Integrity & audit", "🔒", integrity.render, ("MANAGER", "ADMIN")),
]


def main():
    theme.apply()
    if not core.current_user():
        login.render()
        return

    core.boot()
    user = core.current_user()

    with st.sidebar:
        theme.sidebar_brand()
        theme.user_card(user)
        st.divider()

        available = [p for p in PAGES if p[3] is None or user["role"] in p[3]]
        labels = [f"{icon}  {label}" for label, icon, _, _ in available]
        chosen = st.radio("Navigation", labels, label_visibility="collapsed")
        index = labels.index(chosen)

        st.divider()
        if st.button("Sign out", use_container_width=True):
            st.session_state.pop("employee", None)
            st.rerun()

        st.markdown(
            '<div class="bms-side-note">🗄️ MySQL 8 · InnoDB<br><br>'
            "Money moves only through stored procedures. Balances, amounts and "
            "foreign keys are enforced by the database itself, not just by this app.</div>",
            unsafe_allow_html=True,
        )

    available[index][2]()


if __name__ == "__main__":
    main()
