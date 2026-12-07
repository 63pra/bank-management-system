from __future__ import annotations

from flask import Blueprint, redirect, render_template, url_for

from app.utils.decorators import current_user

web = Blueprint("web", __name__)


def _guard():
    return None if current_user() else redirect(url_for("web.login"))


@web.get("/")
def index():
    return redirect(url_for("web.dashboard"))


@web.get("/login")
def login():
    if current_user():
        return redirect(url_for("web.dashboard"))
    return render_template("login.html")


@web.get("/dashboard")
def dashboard():
    return _guard() or render_template("dashboard.html", page="dashboard")


@web.get("/customers")
def customers():
    return _guard() or render_template("customers.html", page="customers")


@web.get("/customers/<int:customer_id>")
def customer_detail(customer_id: int):
    return _guard() or render_template("customer_detail.html",
                                       page="customers", customer_id=customer_id)


@web.get("/accounts")
def accounts():
    return _guard() or render_template("accounts.html", page="accounts")


@web.get("/accounts/<int:account_id>")
def account_detail(account_id: int):
    return _guard() or render_template("account_detail.html",
                                       page="accounts", account_id=account_id)


@web.get("/transactions")
def transactions():
    return _guard() or render_template("transactions.html", page="transactions")


@web.get("/reports")
def reports():
    return _guard() or render_template("reports.html", page="reports")
