"""Analytics.

Every number here comes from report_service, which runs the same queries as
database/analytical_queries.sql: CTEs, window functions (RANK, DENSE_RANK,
moving averages), conditional aggregation, and date bucketing that stays
index-friendly. The charts are a rendering of that SQL, not a replacement
for it -- nothing is aggregated in pandas.
"""

from __future__ import annotations

import altair as alt
import streamlit as st

from app.services import report_service
from bank_ui import core, theme


def render():
    theme.page_header("Reports", "Branch, product, customer and risk analytics", "📈", accent=3)
    branches, products, people, growth, risk = st.tabs(
        ["Branches", "Products", "Customers", "Growth", "Risk"])
    with branches:
        _branches()
    with products:
        _products()
    with people:
        _customers()
    with growth:
        _growth()
    with risk:
        _risk()


def _bar(frame, value_field, label_field, value_title, height=320,
         color=None, horizontal=True):
    """Single-series magnitude: one hue, thin marks, rounded data-ends."""
    colour = color or core.BLUE
    if horizontal:
        encoding = dict(
            y=alt.Y(f"{label_field}:N", sort="-x", title=None),
            x=alt.X(f"{value_field}:Q", title=value_title,
                    axis=alt.Axis(format="~s")),
        )
        radius = dict(cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
    else:
        encoding = dict(
            x=alt.X(f"{label_field}:N", sort="-y", title=None,
                    axis=alt.Axis(labelAngle=0)),
            y=alt.Y(f"{value_field}:Q", title=value_title,
                    axis=alt.Axis(format="~s")),
        )
        radius = dict(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)

    chart = alt.Chart(frame).mark_bar(color=colour, **radius).encode(
        tooltip=[alt.Tooltip(f"{label_field}:N", title=""),
                 alt.Tooltip(f"{value_field}:Q", title=value_title, format=",.2f")],
        **encoding,
    ).properties(height=height)
    return core.style_chart(chart)


def _branches():
    rows = report_service.branch_performance()
    if not rows:
        st.info("No branch data.")
        return
    frame = core.to_df(rows)

    st.markdown("#### Deposits by branch")
    st.altair_chart(_bar(frame, "total_deposits", "branch_name", "Deposits"),
                    use_container_width=True)

    display = frame.copy()
    for column in ("total_balance", "avg_balance", "total_deposits",
                   "total_withdrawals", "net_cash_flow"):
        display[column] = [core.money(r[column]) for r in rows]
    st.dataframe(
        display[["branch_code", "branch_name", "city", "total_customers",
                 "active_accounts", "total_balance", "avg_balance",
                 "total_deposits", "total_withdrawals", "net_cash_flow",
                 "pct_of_deposits"]],
        use_container_width=True, hide_index=True,
        column_config={
            "branch_code": "Code", "branch_name": "Branch", "city": "City",
            "total_customers": "Customers", "active_accounts": "Active a/cs",
            "total_balance": "Holdings", "avg_balance": "Avg balance",
            "total_deposits": "Deposits", "total_withdrawals": "Withdrawals",
            "net_cash_flow": "Net flow", "pct_of_deposits": "% of deposits",
        },
    )
    st.caption(
        "vw_branch_performance aggregates accounts and transactions in two "
        "separate derived tables and joins the results. Joining them first and "
        "then aggregating would multiply each balance by that account's "
        "transaction count — the fan-out bug that silently inflates SUM()."
    )


def _products():
    rows = report_service.account_type_distribution()
    frame = core.to_df(rows)
    left, right = st.columns(2)
    with left:
        st.markdown("#### Accounts per product")
        st.altair_chart(_bar(frame, "account_count", "type_name", "Accounts",
                             height=220, horizontal=False),
                        use_container_width=True)
    with right:
        st.markdown("#### Holdings per product")
        st.altair_chart(_bar(frame, "total_balance", "type_name", "Balance",
                             height=220, horizontal=False, color=core.ORANGE),
                        use_container_width=True)

    display = frame.copy()
    for column in ("total_balance", "avg_balance", "max_balance"):
        display[column] = [core.money(r[column]) for r in rows]
    st.dataframe(display, use_container_width=True, hide_index=True)
    st.caption(
        "account_types is a table rather than an ENUM on accounts because "
        "min_balance and interest_rate are attributes of the *product*. Storing "
        "them per account would repeat one value hundreds of times — the update "
        "anomaly 3NF exists to prevent."
    )

    st.markdown("#### Ledger by transaction type")
    types = report_service.transaction_type_summary()
    tframe = core.to_df(types)
    st.altair_chart(_bar(tframe, "total_amount", "txn_type", "Total value",
                         height=220),
                    use_container_width=True)
    display = tframe.copy()
    for column in ("total_amount", "avg_amount", "min_amount", "max_amount"):
        display[column] = [core.money(r[column]) for r in types]
    st.dataframe(display, use_container_width=True, hide_index=True)


def _customers():
    limit = st.slider("How many", 5, 50, 10)
    rows = report_service.top_customers(limit)
    if not rows:
        st.info("No transaction history.")
        return
    frame = core.to_df(rows)

    st.markdown("#### Top customers by transaction value")
    st.altair_chart(_bar(frame, "total_value", "customer_name", "Total value",
                         height=max(240, 26 * len(rows))),
                    use_container_width=True)

    display = frame.copy()
    for column in ("total_value", "avg_value"):
        display[column] = [core.money(r[column]) for r in rows]
    st.dataframe(
        display[["rank_position", "customer_code", "customer_name", "txn_count",
                 "total_value", "avg_value", "pct_of_total", "last_txn"]],
        use_container_width=True, hide_index=True,
        column_config={"rank_position": "Rank", "customer_code": "Code",
                       "customer_name": "Customer", "txn_count": "Txns",
                       "total_value": "Total", "avg_value": "Average",
                       "pct_of_total": "% of all", "last_txn": "Last activity"},
    )
    st.caption(
        "Ranked with RANK(), not ROW_NUMBER(): two customers with identical "
        "totals should share a position rather than be split arbitrarily."
    )

    st.markdown("#### Largest balances")
    balances = report_service.top_balances(limit)
    bframe = core.to_df(balances)
    bframe["current_balance"] = [core.money(r["current_balance"]) for r in balances]
    st.dataframe(bframe, use_container_width=True, hide_index=True)


def _growth():
    months = st.select_slider("Months", options=[6, 12, 18, 24, 36], value=12)
    rows = report_service.customer_acquisition(months)
    if not rows:
        st.info("No acquisition data.")
        return
    frame = core.to_df(rows)

    st.markdown("#### New customers per month")
    new = alt.Chart(frame).mark_bar(
        color=core.BLUE, cornerRadiusTopLeft=4, cornerRadiusTopRight=4,
    ).encode(
        x=alt.X("month:O", title=None, axis=alt.Axis(labelAngle=0, labelOverlap=True)),
        y=alt.Y("new_customers:Q", title="New customers"),
        tooltip=[alt.Tooltip("month:O", title="Month"),
                 alt.Tooltip("new_customers:Q", title="New"),
                 alt.Tooltip("cumulative_customers:Q", title="Cumulative")],
    ).properties(height=240)
    st.altair_chart(core.style_chart(new), use_container_width=True)

    st.markdown("#### Cumulative customer base")
    st.caption(
        "Plotted as its own chart rather than a second axis on the one above. "
        "Two y-scales would let the crossing point be placed anywhere."
    )
    cumulative = alt.Chart(frame).mark_line(
        color=core.BLUE, strokeWidth=2,
        point=alt.OverlayMarkDef(size=45, filled=True, color=core.BLUE),
    ).encode(
        x=alt.X("month:O", title=None, axis=alt.Axis(labelAngle=0, labelOverlap=True)),
        y=alt.Y("cumulative_customers:Q", title="Customers", scale=alt.Scale(zero=False)),
        tooltip=[alt.Tooltip("month:O", title="Month"),
                 alt.Tooltip("cumulative_customers:Q", title="Total")],
    ).properties(height=240)
    st.altair_chart(core.style_chart(cumulative), use_container_width=True)

    st.markdown("#### KYC and lifecycle breakdown")
    kyc = report_service.kyc_breakdown()
    st.dataframe(core.to_df(kyc), use_container_width=True, hide_index=True)


def _risk():
    st.markdown("#### Unusually active accounts")
    st.caption(
        "Flags accounts more than two standard deviations above the mean "
        "transaction count — the shape of a simple anomaly-detection query, "
        "done with a CTE and STDDEV_POP rather than pulled into Python."
    )
    rows = report_service.high_activity_accounts()
    if rows:
        frame = core.to_df(rows)
        frame["total_value"] = [core.money(r["total_value"]) for r in rows]
        st.dataframe(frame, use_container_width=True, hide_index=True)
    else:
        st.info("Nothing above the threshold.")

    st.divider()
    st.markdown("#### Customers who have never withdrawn")
    st.caption(
        "Written with NOT EXISTS, not NOT IN: if the subquery can produce a "
        "NULL, NOT IN silently returns nothing at all — a classic, very "
        "hard-to-spot SQL bug."
    )
    dormant = report_service.dormant_customers()
    if dormant:
        frame = core.to_df(dormant)
        frame["total_balance"] = [core.money(r["total_balance"]) for r in dormant]
        st.dataframe(frame, use_container_width=True, hide_index=True)
    else:
        st.info("Every customer has withdrawn at least once.")
