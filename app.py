from datetime import date

import pandas as pd
import streamlit as st

import bank

st.set_page_config(page_title="Bank Management System", layout="wide")


def try_run(func, *args):
    # runs a bank function and shows the error on screen instead of crashing
    try:
        return True, func(*args)
    except Exception as e:
        st.error(str(e))
        return False, None


def table(rows):
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


# ---------------- login ----------------

if "user" not in st.session_state:
    st.title("Bank Management System")
    with st.form("login"):
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        if st.form_submit_button("Login"):
            ok, user = try_run(bank.login, email, password)
            if ok:
                st.session_state.user = user
                st.rerun()
    st.stop()

user = st.session_state.user
st.sidebar.write(f"**{user['name']}** ({user['role']})")
if st.sidebar.button("Logout"):
    del st.session_state.user
    st.rerun()
page = st.sidebar.radio("Menu", ["Dashboard", "Customers", "Accounts", "Transactions", "Reports"])
st.title(page)


# ---------------- dashboard ----------------

if page == "Dashboard":
    n = bank.dashboard_numbers()
    c = st.columns(5)
    c[0].metric("Active Customers", n["customers"])
    c[1].metric("Open Accounts", n["accounts"])
    c[2].metric("Total Balance", f"₹{n['total_balance'] or 0:,.0f}")
    c[3].metric("Today's Transactions", n["today_txns"])
    c[4].metric("Pending KYC", n["pending_kyc"])

    left, right = st.columns(2)
    for col, name, columns in [(left, "Monthly money in vs money out", ["money_in", "money_out"]),
                               (right, "Accounts by type", ["accounts"])]:
        col.subheader(name)
        df = pd.DataFrame(bank.run_report(name))
        if not df.empty:
            col.bar_chart(df.set_index(df.columns[0])[columns].astype(float))

    st.subheader("Recent transactions")
    table(bank.get_transactions(limit=10))


# ---------------- customers ----------------

elif page == "Customers":
    tab1, tab2, tab3 = st.tabs(["All Customers", "Add Customer", "Manage Customer"])

    with tab1:
        c = st.columns([2, 1, 1])
        search = c[0].text_input("Search by name, phone or email")
        kyc = c[1].selectbox("KYC", ["", "PENDING", "VERIFIED", "REJECTED"])
        status = c[2].selectbox("Status", ["", "ACTIVE", "INACTIVE"])
        table(bank.get_customers(search, kyc, status))

    with tab2:
        with st.form("add_customer", clear_on_submit=True):
            c = st.columns(2)
            data = {
                "first_name": c[0].text_input("First name"),
                "last_name": c[1].text_input("Last name"),
                "dob": c[0].date_input("Date of birth", date(2000, 1, 1), date(1920, 1, 1), date.today()),
                "email": c[1].text_input("Email"),
                "phone": c[0].text_input("Phone (10 digits)"),
                "city": c[1].text_input("City"),
            }
            if st.form_submit_button("Add Customer"):
                ok, new_id = try_run(bank.add_customer, data, user)
                if ok:
                    st.success(f"Customer added with ID {new_id}")

    with tab3:
        customer_id = st.number_input("Customer ID", min_value=1, step=1)
        ok, customer = try_run(bank.get_customer, customer_id)
        if ok:
            st.write(f"**{customer['first_name']} {customer['last_name']}** | "
                     f"KYC: {customer['kyc_status']} | Status: {customer['status']}")
            with st.form("edit_customer"):
                email = st.text_input("Email", customer["email"])
                phone = st.text_input("Phone", customer["phone"])
                city = st.text_input("City", customer["city"])
                if st.form_submit_button("Update") and try_run(bank.update_customer, customer_id, email, phone, city, user)[0]:
                    st.success("Customer updated")

            c = st.columns(3)
            new_kyc = c[0].selectbox("KYC status", ["VERIFIED", "REJECTED", "PENDING"])
            if c[0].button("Update KYC") and try_run(bank.set_kyc, customer_id, new_kyc, user)[0]:
                st.success("KYC updated")
            if c[1].button("Deactivate Customer") and try_run(bank.deactivate_customer, customer_id, user)[0]:
                st.success("Customer deactivated")
            if c[2].button("Delete Customer") and try_run(bank.delete_customer, customer_id, user)[0]:
                st.success("Customer deleted")

            st.subheader("Accounts")
            table(bank.get_accounts(customer_id=customer_id))


# ---------------- accounts ----------------

elif page == "Accounts":
    tab1, tab2, tab3 = st.tabs(["All Accounts", "Open Account", "Manage Account"])

    with tab1:
        c = st.columns([2, 1, 1])
        search = c[0].text_input("Search by account number or name")
        status = c[1].selectbox("Status", ["", "ACTIVE", "FROZEN", "DORMANT", "CLOSED"])
        acc_type = c[2].selectbox("Type", ["", "SAVINGS", "CURRENT", "SALARY"])
        table(bank.get_accounts(search, status, acc_type))

    with tab2:
        branches = {b["branch_name"]: b["branch_id"] for b in bank.fetch_all("SELECT * FROM branches")}
        with st.form("open_account"):
            customer_id = st.number_input("Customer ID", min_value=1, step=1)
            branch = st.selectbox("Branch", list(branches))
            acc_type = st.selectbox("Account type", ["SAVINGS", "CURRENT", "SALARY"])
            first_deposit = st.number_input("Opening deposit", min_value=0.0, step=500.0)
            st.caption("Minimum opening deposit: Savings ₹1,000 | Current ₹5,000 | Salary ₹0")
            if st.form_submit_button("Open Account"):
                ok, number = try_run(bank.open_account, customer_id, branches[branch], acc_type, first_deposit, user)
                if ok:
                    st.success(f"Account opened: {number}")

    with tab3:
        number = st.text_input("Account number").strip()
        if number:
            ok, acc = try_run(bank.get_account, number)
            if ok:
                c = st.columns(4)
                c[0].metric("Balance", f"₹{acc['balance']:,.2f}")
                c[1].metric("Type", acc["type_name"])
                c[2].metric("Status", acc["status"])
                c[3].metric("Customer", acc["customer_name"])
                new_status = st.selectbox("Change status", ["ACTIVE", "FROZEN", "DORMANT", "CLOSED"])
                if st.button("Update Status") and try_run(bank.change_account_status, number, new_status, user)[0]:
                    st.success("Status updated")
                st.subheader("Statement")
                table(bank.get_transactions(number))


# ---------------- transactions ----------------

elif page == "Transactions":
    tabs = st.tabs(["Deposit", "Withdraw", "Transfer", "History"])

    for tab, txn_type in [(tabs[0], "DEPOSIT"), (tabs[1], "WITHDRAWAL")]:
        with tab, st.form(txn_type, clear_on_submit=True):
            number = st.text_input("Account number")
            amount = st.number_input("Amount", min_value=0.0, step=100.0)
            channel = st.selectbox("Channel", ["BRANCH", "ATM", "ONLINE", "UPI"])
            desc = st.text_input("Description")
            if st.form_submit_button(txn_type.title()):
                ok, result = try_run(bank.cash_transaction, txn_type, number.strip(), amount, channel, desc, user)
                if ok:
                    st.success(f"Done. Reference {result[0]}, new balance ₹{result[1]:,.2f}")

    with tabs[2], st.form("transfer", clear_on_submit=True):
        from_acc = st.text_input("From account")
        to_acc = st.text_input("To account")
        amount = st.number_input("Amount", min_value=0.0, step=100.0)
        desc = st.text_input("Description")
        if st.form_submit_button("Transfer"):
            ok, ref = try_run(bank.transfer, from_acc.strip(), to_acc.strip(), amount, desc, user)
            if ok:
                st.success(f"Transfer done. Reference {ref}")

    with tabs[3]:
        c = st.columns(5)
        number = c[0].text_input("Account no")
        txn_type = c[1].selectbox("Type", ["", "DEPOSIT", "WITHDRAWAL", "TRANSFER_IN", "TRANSFER_OUT"])
        from_date = c[2].date_input("From", None)
        to_date = c[3].date_input("To", None)
        ref = c[4].text_input("Reference no")
        table(bank.get_transactions(number.strip(), txn_type, from_date, to_date, ref.strip().upper()))


# ---------------- reports ----------------

elif page == "Reports":
    name = st.selectbox("Select report", list(bank.REPORTS))
    df = pd.DataFrame(bank.run_report(name))
    table(df)
    if not df.empty and name != "Audit log":
        st.bar_chart(df.set_index(df.columns[0]).apply(pd.to_numeric, errors="coerce").dropna(axis=1))
