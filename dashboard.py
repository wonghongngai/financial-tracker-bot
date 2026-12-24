"""Streamlit dashboard: streamlit run dashboard.py."""

from datetime import datetime
import pandas as pd
import streamlit as st

from tracker.config import TZ
from tracker.news.pipeline import recent, update
from tracker.db import connect, init_db
from tracker.holdings import import_holdings, load_holdings
from tracker.portfolio import build_positions, totals, weights
from tracker.prices import latest_closes, refresh


def money(value: float | None) -> str:
    """Format an SGD amount, or "n/a" when it is missing."""
    return "n/a" if value is None else f"S${value:,.2f}"


def sidebar(conn) -> None:
    """Price refresh and CSV import controls."""
    with st.sidebar:
        if st.button("Refresh prices"):
            with st.spinner("Fetching prices..."):
                failed = refresh(conn)
            if failed:
                st.warning(f"Failed: {', '.join(failed)}")
            else:
                st.success("Prices updated.")

        if st.button("Refresh news"):
            with st.spinner("Fetching news..."):
                count, failed = update(conn)
            st.success(f"{count} new articles.")
            if failed:
                st.warning(f"Failed: {', '.join(failed)}")

        file = st.file_uploader("Holdings CSV", type="csv")
        replace = st.checkbox("Replace all existing holdings")
        if st.button("Import", disabled=file is None) and file:
            count, errors = import_holdings(conn, file.getvalue(), replace)
            if errors:
                st.error("Nothing imported.")
                st.code("\n".join(errors))
            else:
                st.success(f"Imported {count} holdings.")


def news_section(conn, positions) -> None:
    st.subheader("Recent news")
    for p in positions:
        articles = recent(conn, p.ticker, p.sector)
        with st.expander(f"{p.ticker} · {p.name} ({len(articles)})"):
            if not articles:
                st.write("No recent news.")
                continue
            rows = [
                {
                    "When (SGT)": datetime.fromisoformat(a["published_at"])
                    .astimezone(TZ)
                    .strftime("%d %b %H:%M"),
                    "Headline": a["title"],
                    "About": "company" if a["company"] else "sector",
                    "Source": a["source"],
                    "Link": a["url"],
                }
                for a in articles
            ]
            st.dataframe(
                rows,
                hide_index=True,
                column_config={
                    "Link": st.column_config.LinkColumn(display_text="open")
                },
            )


def main() -> None:
    """Draw the whole page."""
    st.set_page_config(page_title="Portfolio", layout="wide")
    st.title("Portfolio")
    conn = connect()
    init_db(conn)
    sidebar(conn)

    holdings = load_holdings(conn)
    if not holdings:
        st.info("No holdings yet. Import a CSV from the sidebar.")
        return
    closes = latest_closes(conn)
    try:
        positions = build_positions(holdings, closes)
    except ValueError as e:
        st.error(str(e))
        return
    total = totals(positions)

    a, b = st.columns(2)
    c, d = st.columns(2)
    a.metric("Total value", money(total["value_sgd"]))
    pct = total["pnl_pct"]
    b.metric(
        "Total P&L", money(total["pnl_sgd"]), None if pct is None else f"{pct:.1%}"
    )
    c.metric("Today's change", money(total["day_change_sgd"]))
    d.metric("Holdings", len(positions))
    if total["missing"]:
        st.warning(
            f"Not included in totals (no price or FX): {', '.join(total['missing'])}"
        )
    st.caption("P&L uses today's FX rate, so currency gains are not shown separately.")

    st.subheader("Positions")
    rows = [
        {
            "Ticker": p.ticker,
            "Value SGD": p.value_sgd,
            "P&L SGD": p.pnl_sgd,
            "P&L %": None if p.pnl_pct is None else p.pnl_pct * 100,
            "Day SGD": p.day_change_sgd,
            "Weight %": (
                None if p.value_sgd is None else p.value_sgd / total["value_sgd"] * 100
            ),
            "Shares": p.shares,
            "Avg cost": p.avg_cost,
            "Price": p.price,
            "Currency": p.currency,
            "Name": p.name,
        }
        for p in positions
    ]
    two_dp = st.column_config.NumberColumn(format="%.2f")
    numeric = ["Value SGD", "P&L SGD", "P&L %", "Day SGD", "Weight %"]
    st.dataframe(rows, hide_index=True, column_config={k: two_dp for k in numeric})

    left, right = st.columns(2)
    for column, key, title in (
        (left, "ticker", "By stock"),
        (right, "sector", "By sector"),
    ):
        column.subheader(title)
        column.bar_chart(pd.Series(weights(positions, key), name="Weight %") * 100)

    st.subheader("By broker")
    brokers = []
    for broker in sorted({h.broker for h in holdings}):
        t = totals(build_positions([h for h in holdings if h.broker == broker], closes))
        brokers.append(
            {
                "Broker": broker,
                "Value SGD": t["value_sgd"],
                "P&L SGD": t["pnl_sgd"],
                "Day SGD": t["day_change_sgd"],
            }
        )
    st.dataframe(
        brokers, hide_index=True, column_config={k: two_dp for k in numeric}
    )
    news_section(conn, positions)


main()
