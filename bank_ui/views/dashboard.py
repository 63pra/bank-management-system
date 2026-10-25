"""Dashboard: headline numbers, the 12-month money trend, and recent activity."""

from __future__ import annotations

import altair as alt
import streamlit as st

from app.services import report_service, transaction_service
from bank_ui import core, theme


def render():
    theme.page_header("Dashboard", "Headline numbers, money trends and the latest activity", "📊", accent=0)

    stats = report_service.dashboard()

    core.kpi_row([
        ("Customers", f"{stats['active_customers']:,}",
         f"{stats['total_customers']:,} total"),
        ("Accounts", f"{stats['active_accounts']:,}",
         f"{stats['total_accounts']:,} total"),
        ("Total holdings", core.compact(stats["total_holdings"]),
         f"across {stats['branches']} branches"),
        ("Ledger rows", f"{stats['transaction_count']:,}",
         "append-only"),
    ])

    core.kpi_row([
        ("Deposits", core.compact(stats["total_deposits"]),
         f"{stats['deposit_count']:,} credits"),
        ("Withdrawals", core.compact(stats["total_withdrawals"]),
         f"{stats['withdrawal_count']:,} debits"),
        ("Net inflow",
         core.compact(stats["total_deposits"] - stats["total_withdrawals"]),
         "deposits minus withdrawals"),
        ("Avg holding",
         core.compact(stats["total_holdings"] / stats["total_accounts"])
         if stats["total_accounts"] else "—",
         "per account"),
    ])

    st.divider()
    _trend()

    st.divider()
    st.markdown("#### Recent activity")
    recent = transaction_service.recent(12)
    frame = core.to_df(recent)
    if frame.empty:
        st.info("No transactions yet.")
        return
    frame["amount"] = [core.money(row["amount"]) for row in recent]
    frame["balance_after"] = [core.money(row["balance_after"]) for row in recent]
    st.dataframe(
        frame[["txn_date", "reference_no", "account_number", "customer_name",
               "txn_type", "direction", "amount", "balance_after"]],
        use_container_width=True, hide_index=True,
        column_config={
            "txn_date": st.column_config.DatetimeColumn("When", format="DD MMM YYYY HH:mm"),
            "reference_no": "Reference",
            "account_number": "Account",
            "customer_name": "Customer",
            "txn_type": "Type",
            "direction": "Dr/Cr",
            "amount": "Amount",
            "balance_after": "Balance after",
        },
    )


def _trend():
    """Deposits vs withdrawals per month.

    Two series of the same measure and the same scale, so they share one axis.
    A second y-axis for withdrawals would be the classic dual-axis mistake:
    it lets you place the two lines wherever you like by choosing the scales,
    which makes any crossing point meaningless.
    """
    months = st.select_slider("Months", options=[6, 12, 18, 24], value=12)
    rows = report_service.monthly_trend(months)
    if not rows:
        st.info("Not enough history to plot.")
        return

    frame = core.to_df(rows)

    long = frame.melt(
        id_vars="month", value_vars=["deposits", "withdrawals"],
        var_name="series", value_name="amount",
    )
    long["series"] = long["series"].str.capitalize()

    scale = alt.Scale(domain=["Deposits", "Withdrawals"],
                      range=[core.BLUE, core.ORANGE])

    hover = alt.selection_point(fields=["month"], nearest=True,
                                on="mouseover", empty=False)

    base = alt.Chart(long).encode(
        x=alt.X("month:O", title=None,
                axis=alt.Axis(labelAngle=0, labelOverlap=True)),
        y=alt.Y("amount:Q", title="Rupees",
                axis=alt.Axis(format="~s")),
        color=alt.Color("series:N", title=None, scale=scale),
    )

    line = base.mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=45, filled=True))
    points = base.mark_point(size=120, opacity=0).add_params(hover)
    labels = base.mark_point(size=90, filled=True, stroke="white", strokeWidth=2).transform_filter(hover)

    tooltip = base.mark_rule(color=core.GRID, strokeWidth=1).encode(
        opacity=alt.condition(hover, alt.value(0.9), alt.value(0)),
        tooltip=[alt.Tooltip("month:O", title="Month"),
                 alt.Tooltip("series:N", title="Series"),
                 alt.Tooltip("amount:Q", title="Amount", format=",.2f")],
    ).transform_filter(hover)

    st.markdown("#### Deposits vs withdrawals")
    st.caption(
        "The first and last buckets are partial months — the window is "
        "*n* months back from the newest transaction, not whole calendar "
        "months — so both ends sit low. Read the shape between them."
    )
    st.altair_chart(
        core.style_chart((line + points + tooltip + labels).properties(height=280)),
        use_container_width=True,
    )

    # Net flow reads as polarity, not magnitude, so it gets the diverging pair
    # (blue for positive, red for negative) rather than a single hue.
    st.markdown("#### Net monthly flow")
    net = alt.Chart(frame).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4,
                                    cornerRadiusBottomLeft=4,
                                    cornerRadiusBottomRight=4).encode(
        x=alt.X("month:O", title=None, axis=alt.Axis(labelAngle=0, labelOverlap=True)),
        y=alt.Y("net_flow:Q", title="Net (deposits - withdrawals)",
                axis=alt.Axis(format="~s")),
        color=alt.condition(alt.datum.net_flow >= 0,
                            alt.value(core.BLUE), alt.value(core.CRITICAL)),
        tooltip=[alt.Tooltip("month:O", title="Month"),
                 alt.Tooltip("net_flow:Q", title="Net flow", format=",.2f"),
                 alt.Tooltip("txn_count:Q", title="Transactions", format=",")],
    ).properties(height=200)
    st.altair_chart(core.style_chart(net), use_container_width=True)
