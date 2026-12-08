from datetime import date

import pandas as pd
import streamlit as st

import bank

st.set_page_config(page_title="Bank Management System", layout="wide")


def try_run(func, *args, **kwargs):
    # runs a bank function and shows the error on screen instead of crashing
    try:
        return True, func(*args, **kwargs)
    except Exception as e:
        st.error(str(e))
        return False, None


def table(rows):
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


def report(name):
    return pd.DataFrame(bank.fetch_all(bank.REPORTS[name]))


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
    st.session_state.pop("user")
    st.rerun()
page = st.sidebar.radio("Menu", ["Dashboard", "Customers", "Accounts", "Transactions", "Reports"])
st.title(page)

if page == "Dashboard":
    n = bank.dashboard_numbers()
    labels = {"customers": "Active Customers", "accounts": "Open Accounts", "total_balance": "Total Balance",
              "today_txns": "Today's Transactions", "pending_kyc": "Pending KYC"}
    for col, (key, label) in zip(st.columns(5), labels.items()):
        col.metric(label, f"{n[key] or 0:,.0f}")
    left, right = st.columns(2)
    for col, name, columns in [(left, "Monthly money in vs money out", ["money_in", "money_out"]),
                               (right, "Accounts by type", ["accounts"])]:
        col.subheader(name)
        df = report(name)
        col.bar_chart(df.set_index(df.columns[0])[columns].astype(float))
    st.subheader("Recent transactions")
    table(bank.get_transactions(limit=10))

elif page == "Customers":
    tab1, tab2, tab3 = st.tabs(["All Customers", "Add Customer", "Manage Customer"])
    with tab1:
        c = st.columns([2, 1, 1])
        table(bank.get_customers(c[0].text_input("Search by name, phone or email"),
                                 c[1].selectbox("KYC", ["", "PENDING", "VERIFIED", "REJECTED"]),
                                 c[2].selectbox("Status", ["", "ACTIVE", "INACTIVE"])))

    with tab2, st.form("add_customer", clear_on_submit=True):
        c = st.columns(2)
        data = {"first_name": c[0].text_input("First name"), "last_name": c[1].text_input("Last name"),
                "dob": c[0].date_input("Date of birth", date(2000, 1, 1), date(1920, 1, 1), date.today()),
                "email": c[1].text_input("Email"), "phone": c[0].text_input("Phone (10 digits)"),
                "city": c[1].text_input("City")}
        if st.form_submit_button("Add Customer"):
            ok, new_id = try_run(bank.add_customer, data, user)
            if ok:
                st.success(f"Customer added with ID {new_id}")

    with tab3:
        customer_id = st.number_input("Customer ID", min_value=1, step=1)
        ok, cust = try_run(bank.get_customer, customer_id)
        if ok:
            st.write(f"**{cust['first_name']} {cust['last_name']}** | KYC: {cust['kyc_status']} | {cust['status']}")
            with st.form("edit_customer"):
                email, phone, city = [st.text_input(f.title(), cust[f]) for f in ["email", "phone", "city"]]
                if st.form_submit_button("Update") and try_run(bank.update_customer, customer_id, email, phone, city, user)[0]:
                    st.success("Customer updated")
            c = st.columns(3)
            new_kyc = c[0].selectbox("KYC status", ["VERIFIED", "REJECTED", "PENDING"])
            if c[0].button("Update KYC") and try_run(bank.set_customer_status, customer_id, "kyc_status", new_kyc, user)[0]:
                st.success("KYC updated")
            if c[1].button("Deactivate") and try_run(bank.set_customer_status, customer_id, "status", "INACTIVE", user)[0]:
                st.success("Customer deactivated")
            if c[2].button("Delete") and try_run(bank.delete_customer, customer_id, user)[0]:
                st.success("Customer deleted")
            table(bank.get_accounts(customer_id=customer_id))

elif page == "Accounts":
    tab1, tab2, tab3 = st.tabs(["All Accounts", "Open Account", "Manage Account"])
    with tab1:
        c = st.columns([2, 1, 1])
        table(bank.get_accounts(c[0].text_input("Search by account number or name"),
                                c[1].selectbox("Status", ["", "ACTIVE", "FROZEN", "DORMANT", "CLOSED"]),
                                c[2].selectbox("Type", ["", "SAVINGS", "CURRENT", "SALARY"])))

    with tab2, st.form("open_account"):
        branches = {b["branch_name"]: b["branch_id"] for b in bank.fetch_all("SELECT * FROM branches")}
        customer_id = st.number_input("Customer ID", min_value=1, step=1)
        branch = st.selectbox("Branch", list(branches))
        acc_type = st.selectbox("Account type", ["SAVINGS", "CURRENT", "SALARY"])
        first_deposit = st.number_input("Opening deposit (min: Savings 1000, Current 5000, Salary 0)", 0.0, step=500.0)
        if st.form_submit_button("Open Account"):
            ok, number = try_run(bank.open_account, customer_id, branches[branch], acc_type, first_deposit, user)
            if ok:
                st.success(f"Account opened: {number}")

    with tab3:
        number = st.text_input("Account number").strip()
        ok, acc = try_run(bank.get_account, number) if number else (False, None)
        if ok:
            for col, key in zip(st.columns(4), ["balance", "type_name", "status", "customer_name"]):
                col.metric(key.replace("_", " ").title(), str(acc[key]))
            new_status = st.selectbox("Change status", ["ACTIVE", "FROZEN", "DORMANT", "CLOSED"])
            if st.button("Update Status") and try_run(bank.change_account_status, number, new_status, user)[0]:
                st.success("Status updated")
            table(bank.get_transactions(number))

elif page == "Transactions":
    tabs = st.tabs(["Deposit", "Withdraw", "Transfer", "History"])
    for tab, name in zip(tabs, ["Deposit", "Withdraw", "Transfer"]):
        with tab, st.form(name, clear_on_submit=True):
            if name == "Transfer":
                from_acc, to_acc = st.text_input("From account").strip(), st.text_input("To account").strip()
            else:
                number = st.text_input("Account number").strip()
                from_acc, to_acc = (None, number) if name == "Deposit" else (number, None)
            amount = st.number_input("Amount", min_value=0.0, step=100.0)
            channel = st.selectbox("Channel", ["BRANCH", "ATM", "ONLINE", "UPI"])
            desc = st.text_input("Description")
            if st.form_submit_button(name):
                ok, result = try_run(bank.move_money, user, amount, from_acc, to_acc, channel, desc)
                if ok:
                    st.success(f"Done. Reference {result[0]}, balance {result[1]:,.2f}")

    with tabs[3]:
        c = st.columns(5)
        table(bank.get_transactions(c[0].text_input("Account no").strip(),
                                    c[1].selectbox("Type", ["", "DEPOSIT", "WITHDRAWAL", "TRANSFER_IN", "TRANSFER_OUT"]),
                                    c[2].date_input("From", None), c[3].date_input("To", None),
                                    c[4].text_input("Reference no").strip().upper()))

elif page == "Reports":
    name = st.selectbox("Select report", list(bank.REPORTS))
    df = report(name)
    table(df)
    if not df.empty and name != "Audit log":
        st.bar_chart(df.set_index(df.columns[0]).apply(pd.to_numeric, errors="coerce").dropna(axis=1))
