"""All REST endpoints.

Rules that hold everywhere in this file:
  * no SQL, and no business rule -- those live in app/services/
  * every handler either returns ok()/created() or raises an AppError; the
    error handlers in app/__init__.py turn those into JSON with the right code
  * every mutating endpoint carries @login_required, and the destructive ones
    additionally carry @role_required
"""

from __future__ import annotations

from flask import Blueprint, request, session

from app.services import (
    account_service,
    auth_service,
    customer_service,
    report_service,
    transaction_service,
)
from app.utils import validators as v
from app.utils.decorators import current_user, login_required, role_required
from app.utils.responses import created, ok, paginated

api = Blueprint("api", __name__, url_prefix="/api")


def body() -> dict:
    return request.get_json(silent=True) or {}


def page_args() -> tuple[int, int, int]:
    limit, offset = v.as_pagination(request.args)
    return limit, offset, (offset // limit) + 1


# =============================================================================
#  Auth
# =============================================================================
@api.post("/auth/login")
def login():
    data = body()
    employee = auth_service.authenticate(data.get("email"), data.get("password"))

    session.clear()
    session.permanent = True
    session.update({
        "employee_id": employee["employee_id"],
        "employee_code": employee["employee_code"],
        "full_name": employee["full_name"],
        "role": employee["role"],
        "branch_id": employee["branch_id"],
    })
    return ok(employee)


@api.post("/auth/logout")
def logout():
    session.clear()
    return ok({"logged_out": True})


@api.get("/auth/me")
@login_required
def me():
    return ok(current_user())


# =============================================================================
#  Customers
# =============================================================================
@api.get("/customers")
@login_required
def list_customers():
    limit, offset, page = page_args()
    rows, total = customer_service.list_customers(
        search=request.args.get("search"),
        status=request.args.get("status"),
        kyc_status=request.args.get("kyc_status"),
        sort_by=request.args.get("sort_by", "created"),
        direction=request.args.get("direction", "desc"),
        limit=limit, offset=offset)
    return paginated(rows, total, page, limit)


@api.get("/customers/<int:customer_id>")
@login_required
def get_customer(customer_id: int):
    return ok(customer_service.get(customer_id))


@api.get("/customers/<int:customer_id>/summary")
@login_required
def customer_summary(customer_id: int):
    return ok(customer_service.get_summary(customer_id))


@api.get("/customers/<int:customer_id>/accounts")
@login_required
def customer_accounts(customer_id: int):
    limit, offset, page = page_args()
    rows, total = account_service.list_accounts(
        customer_id=customer_id, limit=limit, offset=offset)
    return paginated(rows, total, page, limit)


@api.post("/customers")
@login_required
def create_customer():
    return created(customer_service.create(body(), current_user()))


@api.put("/customers/<int:customer_id>")
@login_required
def update_customer(customer_id: int):
    return ok(customer_service.update(customer_id, body(), current_user()))


@api.patch("/customers/<int:customer_id>/kyc")
@role_required("MANAGER", "ADMIN")
def update_kyc(customer_id: int):
    return ok(customer_service.set_kyc(
        customer_id, body().get("kyc_status"), current_user()))


@api.patch("/customers/<int:customer_id>/deactivate")
@role_required("MANAGER", "ADMIN")
def deactivate_customer(customer_id: int):
    return ok(customer_service.deactivate(customer_id, current_user()))


@api.delete("/customers/<int:customer_id>")
@role_required("ADMIN")
def delete_customer(customer_id: int):
    return ok(customer_service.delete(customer_id, current_user()))


# =============================================================================
#  Accounts
# =============================================================================
@api.get("/accounts")
@login_required
def list_accounts():
    limit, offset, page = page_args()
    rows, total = account_service.list_accounts(
        search=request.args.get("search"),
        status=request.args.get("status"),
        account_type=request.args.get("account_type"),
        branch_id=request.args.get("branch_id"),
        sort_by=request.args.get("sort_by", "opened"),
        direction=request.args.get("direction", "desc"),
        limit=limit, offset=offset)
    return paginated(rows, total, page, limit)


@api.get("/accounts/<int:account_id>")
@login_required
def get_account(account_id: int):
    return ok(account_service.get(account_id))


@api.get("/accounts/<int:account_id>/balance")
@login_required
def get_balance(account_id: int):
    return ok(account_service.balance(account_id))


@api.get("/accounts/<int:account_id>/transactions")
@login_required
def account_transactions(account_id: int):
    limit, offset, page = page_args()
    rows, total = transaction_service.history(
        account_id,
        txn_type=request.args.get("type"),
        date_from=request.args.get("from"),
        date_to=request.args.get("to"),
        reference_no=request.args.get("reference_no"),
        sort_by=request.args.get("sort_by", "date"),
        direction=request.args.get("direction", "desc"),
        limit=limit, offset=offset)
    return paginated(rows, total, page, limit)


@api.post("/accounts")
@login_required
def create_account():
    return created(account_service.create(body(), current_user()))


@api.put("/accounts/<int:account_id>")
@role_required("MANAGER", "ADMIN")
def update_account(account_id: int):
    return ok(account_service.set_status(
        account_id, body().get("status"), current_user()))


@api.patch("/accounts/<int:account_id>/close")
@role_required("MANAGER", "ADMIN")
def close_account(account_id: int):
    return ok(account_service.close(account_id, current_user()))


# =============================================================================
#  Transactions
# =============================================================================
@api.post("/transactions/deposit")
@login_required
def deposit():
    data = body()
    return created(transaction_service.deposit(
        data.get("account_id"), data.get("amount"),
        data.get("channel", "BRANCH"), data.get("description"),
        current_user()))


@api.post("/transactions/withdraw")
@login_required
def withdraw():
    data = body()
    return created(transaction_service.withdraw(
        data.get("account_id"), data.get("amount"),
        data.get("channel", "BRANCH"), data.get("description"),
        current_user()))


@api.post("/transactions/transfer")
@login_required
def transfer():
    data = body()
    return created(transaction_service.transfer(
        data.get("from_account_id"), data.get("to_account_id"),
        data.get("amount"), data.get("description"), current_user()))


@api.get("/transactions/recent")
@login_required
def recent_transactions():
    return ok(transaction_service.recent(request.args.get("limit", 10)))


@api.get("/transactions/<reference_no>")
@login_required
def transaction_by_reference(reference_no: str):
    return ok(transaction_service.get_by_reference(reference_no))


# =============================================================================
#  Reference data
# =============================================================================
@api.get("/branches")
@login_required
def branches():
    return ok(account_service.branches())


@api.get("/account-types")
@login_required
def account_types():
    return ok(account_service.account_types())


# =============================================================================
#  Reports
# =============================================================================
@api.get("/reports/dashboard")
@login_required
def dashboard():
    return ok(report_service.dashboard())


@api.get("/reports/monthly-trend")
@login_required
def monthly_trend():
    return ok(report_service.monthly_trend(request.args.get("months", 12)))


@api.get("/reports/top-customers")
@login_required
def top_customers():
    return ok(report_service.top_customers(request.args.get("limit", 10)))


@api.get("/reports/top-balances")
@login_required
def top_balances():
    return ok(report_service.top_balances(request.args.get("limit", 10)))


@api.get("/reports/branch-performance")
@login_required
def branch_performance():
    return ok(report_service.branch_performance())


@api.get("/reports/account-types")
@login_required
def account_type_distribution():
    return ok(report_service.account_type_distribution())


@api.get("/reports/transaction-types")
@login_required
def transaction_types():
    return ok(report_service.transaction_type_summary())


@api.get("/reports/customer-acquisition")
@login_required
def customer_acquisition():
    return ok(report_service.customer_acquisition(request.args.get("months", 12)))


@api.get("/reports/never-withdrawn")
@login_required
def never_withdrawn():
    return ok(report_service.dormant_customers())


@api.get("/reports/high-activity")
@login_required
def high_activity():
    return ok(report_service.high_activity_accounts())


@api.get("/reports/kyc")
@login_required
def kyc():
    return ok(report_service.kyc_breakdown())
