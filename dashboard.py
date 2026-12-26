"""Streamlit dashboard: streamlit run dashboard.py."""

import json
from datetime import datetime
import altair as alt
import pandas as pd
import streamlit as st

from tracker.ai.brief import day_pct, view_history
from tracker.config import TZ
from tracker.news.pipeline import recent, update
from tracker.db import connect, init_db
from tracker.holdings import import_holdings, load_holdings
from tracker.portfolio import build_positions, totals, weights
from tracker.prices import latest_closes, recent_closes, refresh


def money(value: float | None) -> str:
    """Format an SGD amount, or "n/a" when it is missing."""
    return "n/a" if value is None else f"S${value:,.2f}"


def gain_colour(value) -> str:
    """CSS for a table cell: green for a gain, red for a loss, default otherwise."""
    if not value or value != value:
        return ""
    return "color: #0aac23" if value > 0 else "color: #dc3c3d"


def metric_cards(positions, total, closes) -> None:
    """Portfolio value and P&L, plus the day's best and worst stock."""
    value, change, pct = total["value_sgd"], total["day_change_sgd"], total["pnl_pct"]
    before = value - change
    moves = {p.ticker: day_pct(p.ticker, closes) for p in positions}
    moves = {t: m for t, m in moves.items() if m is not None}
    ranked = sorted(moves, key=lambda t: moves[t])

    a, b = st.columns(2)
    c, d = st.columns(2)
    a.metric(
        "Total value",
        money(value),
        f"{change:+,.2f} ({change / before:+.2%}) today" if before else None,
        border=True,
    )
    b.metric(
        "Total P&L",
        money(total["pnl_sgd"]),
        None if pct is None else f"{pct:+.1%}",
        border=True,
    )
    for column, label, i in ((c, "Best today", -1), (d, "Worst today", 0)):
        ticker = ranked[i] if ranked else None
        column.metric(
            label,
            ticker or "n/a",
            f"{moves[ticker]:+.2f}%" if ticker else None,
            border=True,
        )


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
                with st.spinner("Fetching prices..."):
                    failed = refresh(conn)
                st.success(f"Imported {count} holdings.")
                if failed:
                    st.warning(f"No price for: {', '.join(failed)}")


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


STANCE_COLOUR = {"positive": "green", "negative": "red", "neutral": "gray"}


def plain(text: str) -> str:
    """Stop Streamlit reading "S$1 ... S$2" as a maths formula."""
    return text.replace("$", "\\$")


def change_since(view, closes) -> float | None:
    """Price change in % from the last close before the view to the latest close."""
    now, base = closes.get(view["ticker"], (None, None))[0], view["base_close"]
    return None if now is None or not base else (now / base - 1) * 100


def views_section(conn, positions, closes) -> None:
    """Latest AI view per holding, then every past view with the price change since."""
    st.subheader("AI views")
    history = view_history(conn)
    if not history:
        st.write("No AI views yet. They are saved when a brief runs.")
        return
    latest = {v["ticker"]: v for v in reversed(history)}  # newest wins
    held = [(p, latest[p.ticker]) for p in positions if p.ticker in latest]

    columns = st.columns(3)
    for i, (p, v) in enumerate(held):
        with columns[i % 3].container(border=True):
            badge = f"{v['stance']} · {v['confidence']}"
            st.markdown(f"**{p.ticker}** :{STANCE_COLOUR[v['stance']]}-badge[{badge}]")
            st.markdown(plain(v["reasoning"]))
            st.caption(plain(f"Would change if: {v['would_change_if']}"))
            change = change_since(v, closes)
            moved = "n/a"
            if change is not None:
                moved = f":{'red' if change < 0 else 'green'}[{change:+.2f}%]"
            urls = json.loads(v["source_urls"])
            links = " ".join(f"[{n}]({url})" for n, url in enumerate(urls, 1))
            st.markdown(f"Price since {v['date']}: {moved} · Sources: {links}")

    with st.expander(f"View history ({len(history)})"):
        rows = [
            {
                "Date": v["date"],
                "Ticker": v["ticker"],
                "View": v["stance"],
                "Confidence": v["confidence"],
                "Price since %": change_since(v, closes),
                "Reasoning": v["reasoning"],
            }
            for v in history
        ]
        signed = st.column_config.NumberColumn(format="%+.2f")
        st.dataframe(
            pd.DataFrame(rows).style.map(gain_colour, subset=["Price since %"]),
            hide_index=True,
            column_config={"Price since %": signed},
        )
    st.caption("An AI's opinion for personal use, not licensed financial advice.")


def briefs_section(conn) -> None:
    """Pick any stored brief and read it; the newest is shown first."""
    briefs = conn.execute(
        "SELECT created_at, content_md FROM briefs ORDER BY id DESC"
    ).fetchall()
    with st.expander(f"Past briefs ({len(briefs)})"):
        if not briefs:
            st.write("No brief yets")
            return
        labels = [
            datetime.fromisoformat(b["created_at"])
            .astimezone(TZ)
            .strftime("%a %d %b %Y, %H:%M SGT")
            for b in briefs
        ]
        i = st.selectbox("Brief", range(len(briefs)), format_func=lambda n: labels[n])
        st.markdown(plain(briefs[i]["content_md"]).replace("\n", "  \n"))


def pnl_chart(positions) -> alt.Chart:
    """Bars left (loss) or right (gain) of zero, best stock at the top."""
    rows = [
        {
            "Ticker": p.ticker,
            "P&L SGD": p.pnl_sgd,
            "colour": "#dc3c3d" if p.pnl_sgd < 0 else "#0aac23",
        }
        for p in positions
        if p.pnl_sgd is not None
    ]
    return (
        alt.Chart(pd.DataFrame(rows, columns=["Ticker", "P&L SGD", "colour"]))
        .mark_bar(size=18, cornerRadiusEnd=4)
        .encode(
            x=alt.X("P&L SGD:Q", title="P&L (SGD)"),
            y=alt.Y("Ticker:N", sort="-x", title=None),
            color=alt.Color("colour:N", scale=None),
            tooltip=["Ticker:N", alt.Tooltip("P&L SGD:Q", format="+,.2f")],
        )
        .properties(height=300)
    )


def sector_chart(positions) -> alt.Chart:
    """Donut of portfolio weight by sector, with each share written in the legend."""
    rows = [
        {"Sector": f"{sector or 'No sector'} {share:.0%}", "Weight": share}
        for sector, share in weights(positions, "sector").items()
    ]
    return (
        alt.Chart(pd.DataFrame(rows, columns=["Sector", "Weight"]))
        .mark_arc(innerRadius=50, padAngle=0.02, cornerRadius=3)
        .encode(
            theta="Weight:Q",
            # shortcut: 6 theme colours, add more to config.toml past 6 sectors
            color=alt.Color(
                "Sector:N",
                legend=alt.Legend(title=None, orient="bottom", columns=2, labelLimit=0),
            ),
            tooltip=["Sector:N"],
        )
        .properties(height=300)
    )


def overview_section(conn, holdings, positions, total, closes) -> None:
    """Positions table, allocation charts and the per-broker table."""
    st.subheader(f"Positions ({len(positions)})")
    trends = recent_closes(conn)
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
            "Trend": trends.get(p.ticker, []),
            "Shares": p.shares,
            "Avg cost": p.avg_cost,
            "Price": p.price,
            "Currency": p.currency,
            "Name": p.name,
        }
        for p in positions
    ]
    two_dp = st.column_config.NumberColumn(format="%.2f")
    three_dp = st.column_config.NumberColumn(format="%.3f")
    signed = st.column_config.NumberColumn(format="%+.2f")
    gains = ["P&L SGD", "P&L %", "Day SGD"]
    st.dataframe(
        pd.DataFrame(rows).style.map(gain_colour, subset=[*gains]),
        hide_index=True,
        column_config={
            **{k: signed for k in gains},
            **{k: two_dp for k in ("Value SGD", "Shares")},
            **{k: three_dp for k in ("Avg cost", "Price")},
            "Weight %": st.column_config.ProgressColumn(
                format="%.1f%%", min_value=0, max_value=100
            ),
            "Trend": st.column_config.LineChartColumn("Last 10 closes", color="auto"),
        },
    )

    left, right = st.columns(2)
    left.subheader("P&L by stock")
    left.altair_chart(pnl_chart(positions))
    right.subheader("By sector")
    right.altair_chart(sector_chart(positions))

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
        brokers,
        hide_index=True,
        column_config={"Value SGD": two_dp, "P&L SGD": signed, "Day SGD": signed},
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

    metric_cards(positions, total, closes)
    if total["missing"]:
        st.warning(
            f"Not included in totals (no price or FX): {', '.join(total['missing'])}"
        )
    st.caption("P&L uses today's FX rate, so currency gains are not shown separately.")

    overview, news, ai = st.tabs(["Overview", "News", "AI"])
    with overview:
        overview_section(conn, holdings, positions, total, closes)
    with news:
        news_section(conn, positions)
    with ai:
        views_section(conn, positions, closes)
        briefs_section(conn)


main()
