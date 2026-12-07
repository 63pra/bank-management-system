from datetime import date

import pandas as pd
import streamlit as st

import bank
from bank import BankError

st.set_page_config(page_title="Bank Management System", layout="wide")


def show_error(func, *args):
    try:
        result = func(*args)
        return True, result
    except BankError as e:
        st.error(str(e))
    except Exception as e:
        st.error(f"Something went wrong: {e}")
    return False, None


# ---------------- login ----------------

if "user" not in st.session_state:
    st.title("Bank Management System")
    st.subheader("Staff Login")
    with st.form("login"):
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        if st.form_submit_button("Login"):
            ok, user = show_error(bank.login, email, password)
            if ok:
                st.session_state.user = user
                st.rerun()
    st.stop()

user = st.session_state.user
st.sidebar.write(f"**{user['name']}**")
st.sidebar.write(f"Role: {user['role']}")
if st.sidebar.button("Logout"):
    del st.session_state.user
    st.rerun()

page = st.sidebar.radio("Menu", ["Dashboard", "Customers", "Accounts", "Transactions", "Reports"])


# ---------------- dashboard ----------------

if page == "Dashboard":
    st.title("Dashboard")
    n = bank.dashboard_numbers()
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Active Customers", n["customers"])
    c2.metric("Open Accounts", n["accounts"])
    c3.metric("Total Balance", f"₹{n['total_balance']:,.0f}")
    c4.metric("Today's Transactions", n["today_txns"])
    c5.metric("Pending KYC", n["pending_kyc"])

    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Money in vs money out")
        trend = pd.DataFrame(bank.run_report("Monthly deposits vs withdrawals"))
        if not trend.empty:
            st.line_chart(trend.set_index("month").astype(float))
    with col2:
        st.subheader("Accounts by type")
        types = pd.DataFrame(bank.run_report("Account type distribution"))
        if not types.empty:
            st.bar_chart(types.set_index("type_name")["accounts"])

    st.subheader("Recent transactions")
    st.dataframe(pd.DataFrame(bank.get_transactions(limit=10)), use_container_width=True, hide_index=True)


# ---------------- customers ----------------

elif page == "Customers":
    st.title("Customers")
    tab1, tab2, tab3 = st.tabs(["All Customers", "Add Customer", "Manage Customer"])

    with tab1:
        c1, c2, c3 = st.columns([2, 1, 1])
        search = c1.text_input("Search by name, phone or email")
        kyc = c2.selectbox("KYC", ["", "PENDING", "VERIFIED", "REJECTED"])
        status = c3.selectbox("Status", ["", "ACTIVE", "INACTIVE"])
        customers = bank.get_customers(search, kyc, status)
        st.write(f"{len(customers)} customers")
        st.dataframe(pd.DataFrame(customers), use_container_width=True, hide_index=True)

    with tab2:
        with st.form("add_customer", clear_on_submit=True):
            c1, c2 = st.columns(2)
            data = {
                "first_name": c1.text_input("First name"),
                "last_name": c2.text_input("Last name"),
                "dob": c1.date_input("Date of birth", value=date(2000, 1, 1),
                                     min_value=date(1920, 1, 1), max_value=date.today()),
                "email": c2.text_input("Email"),
                "phone": c1.text_input("Phone (10 digits)"),
                "city": c2.text_input("City"),
            }
            if st.form_submit_button("Add Customer"):
                ok, new_id = show_error(bank.add_customer, data, user)
                if ok:
                    st.success(f"Customer added with ID {new_id}")

    with tab3:
        customer_id = st.number_input("Customer ID", min_value=1, step=1)
        ok, customer = show_error(bank.get_customer, customer_id)
        if ok:
            st.write(f"**{customer['first_name']} {customer['last_name']}** | "
                     f"KYC: {customer['kyc_status']} | Status: {customer['status']}")

            with st.form("edit_customer"):
                email = st.text_input("Email", customer["email"])
                phone = st.text_input("Phone", customer["phone"])
                city = st.text_input("City", customer["city"])
                if st.form_submit_button("Update"):
                    if show_error(bank.update_customer, customer_id,
                                  {"email": email, "phone": phone, "city": city}, user)[0]:
                        st.success("Customer updated")

            c1, c2, c3 = st.columns(3)
            new_kyc = c1.selectbox("Set KYC", ["VERIFIED", "REJECTED", "PENDING"])
            if c1.button("Update KYC"):
                if show_error(bank.set_kyc, customer_id, new_kyc, user)[0]:
                    st.success("KYC updated")
            if c2.button("Deactivate Customer"):
                if show_error(bank.deactivate_customer, customer_id, user)[0]:
                    st.success("Customer deactivated")
            if c3.button("Delete Customer"):
                if show_error(bank.delete_customer, customer_id, user)[0]:
                    st.success("Customer deleted")

            st.subheader("Accounts of this customer")
            st.dataframe(pd.DataFrame(bank.get_accounts(customer_id=customer_id)),
                         use_container_width=True, hide_index=True)


# ---------------- accounts ----------------

elif page == "Accounts":
    st.title("Accounts")
    tab1, tab2, tab3 = st.tabs(["All Accounts", "Open Account", "Manage Account"])

    with tab1:
        c1, c2, c3 = st.columns([2, 1, 1])
        search = c1.text_input("Search by account number or name")
        status = c2.selectbox("Status", ["", "ACTIVE", "FROZEN", "DORMANT", "CLOSED"])
        acc_type = c3.selectbox("Type", ["", "SAVINGS", "CURRENT", "SALARY"])
        accounts = bank.get_accounts(search, status, acc_type)
        st.write(f"{len(accounts)} accounts")
        df = pd.DataFrame(accounts)
        if not df.empty:
            df = df[["account_number", "customer_name", "type_name", "branch_name", "balance", "status", "opened_date"]]
        st.dataframe(df, use_container_width=True, hide_index=True)

    with tab2:
        branches = bank.fetch_all("SELECT branch_id, branch_name FROM branches")
        branch_names = {b["branch_name"]: b["branch_id"] for b in branches}
        with st.form("open_account"):
            customer_id = st.number_input("Customer ID", min_value=1, step=1)
            branch = st.selectbox("Branch", list(branch_names))
            acc_type = st.selectbox("Account type", ["SAVINGS", "CURRENT", "SALARY"])
            first_deposit = st.number_input("Opening deposit", min_value=0.0, step=500.0)
            st.caption("Minimum opening deposit: Savings ₹1,000 | Current ₹5,000 | Salary ₹0")
            if st.form_submit_button("Open Account"):
                ok, number = show_error(bank.open_account, customer_id, branch_names.get(branch),
                                        acc_type, first_deposit, user)
                if ok:
                    st.success(f"Account opened: {number}")

    with tab3:
        number = st.text_input("Account number")
        if number:
            ok, acc = show_error(bank.get_account, number.strip())
            if ok:
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Balance", f"₹{acc['balance']:,.2f}")
                c2.metric("Type", acc["type_name"])
                c3.metric("Status", acc["status"])
                c4.metric("Customer", acc["customer_name"])

                new_status = st.selectbox("Change status", ["ACTIVE", "FROZEN", "DORMANT"])
                b1, b2 = st.columns(2)
                if b1.button("Update Status"):
                    if show_error(bank.change_account_status, acc["account_number"], new_status, user)[0]:
                        st.success("Status updated")
                if b2.button("Close Account"):
                    if show_error(bank.close_account, acc["account_number"], user)[0]:
                        st.success("Account closed")

                st.subheader("Statement")
                st.dataframe(pd.DataFrame(bank.get_transactions(acc["account_number"])),
                             use_container_width=True, hide_index=True)


# ---------------- transactions ----------------

elif page == "Transactions":
    st.title("Transactions")
    tab1, tab2, tab3, tab4 = st.tabs(["Deposit", "Withdraw", "Transfer", "History"])
    channels = ["BRANCH", "ATM", "ONLINE", "UPI"]

    with tab1:
        with st.form("deposit", clear_on_submit=True):
            number = st.text_input("Account number")
            amount = st.number_input("Amount", min_value=0.0, step=100.0)
            channel = st.selectbox("Channel", channels)
            desc = st.text_input("Description")
            if st.form_submit_button("Deposit"):
                ok, result = show_error(bank.deposit, number.strip(), amount, channel, desc, user)
                if ok:
                    st.success(f"Done. Reference {result[0]}, new balance ₹{result[1]:,.2f}")

    with tab2:
        with st.form("withdraw", clear_on_submit=True):
            number = st.text_input("Account number")
            amount = st.number_input("Amount", min_value=0.0, step=100.0)
            channel = st.selectbox("Channel", channels)
            desc = st.text_input("Description")
            if st.form_submit_button("Withdraw"):
                ok, result = show_error(bank.withdraw, number.strip(), amount, channel, desc, user)
                if ok:
                    st.success(f"Done. Reference {result[0]}, new balance ₹{result[1]:,.2f}")

    with tab3:
        with st.form("transfer", clear_on_submit=True):
            from_acc = st.text_input("From account")
            to_acc = st.text_input("To account")
            amount = st.number_input("Amount", min_value=0.0, step=100.0)
            desc = st.text_input("Description")
            if st.form_submit_button("Transfer"):
                ok, ref = show_error(bank.transfer, from_acc.strip(), to_acc.strip(), amount, desc, user)
                if ok:
                    st.success(f"Transfer done. Reference {ref}")

    with tab4:
        c1, c2, c3, c4, c5 = st.columns(5)
        number = c1.text_input("Account number ")
        txn_type = c2.selectbox("Type", ["", "DEPOSIT", "WITHDRAWAL", "TRANSFER_IN", "TRANSFER_OUT"])
        from_date = c3.date_input("From", value=None)
        to_date = c4.date_input("To", value=None)
        ref = c5.text_input("Reference no")
        rows = bank.get_transactions(number.strip() or None, txn_type or None, from_date, to_date, ref or None)
        st.write(f"{len(rows)} transactions")
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


# ---------------- reports ----------------

elif page == "Reports":
    st.title("Reports")
    name = st.selectbox("Select report", list(bank.REPORTS))
    df = pd.DataFrame(bank.run_report(name))
    st.dataframe(df, use_container_width=True, hide_index=True)
    if not df.empty and len(df.columns) >= 2:
        num_cols = [c for c in df.columns[1:] if c not in ("account_number", "customer")]
        chart = df.set_index(df.columns[0])[num_cols].apply(pd.to_numeric, errors="coerce").dropna(axis=1)
        if not chart.empty:
            st.bar_chart(chart)
