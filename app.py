import os
from datetime import datetime
from urllib.parse import quote

import feedparser
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf

try:
    import finnhub
except ImportError:
    finnhub = None

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None


# ------------------------------------------------------------
# Page setup
# ------------------------------------------------------------
if load_dotenv is not None:
    load_dotenv()

st.set_page_config(page_title="Investment Dashboard", layout="wide")


# ------------------------------------------------------------
# Simple settings
# ------------------------------------------------------------
PORTFOLIO_FILE = "portfolio.csv"
WATCHLIST_FILE = "watchlist.csv"
ALERTS_FILE = "alerts.csv"

NEWS_LIMIT = 8
DEFAULT_CHART_PERIOD = "6mo"
CHART_TEMPLATE = "plotly_dark"


# ------------------------------------------------------------
# Professional dark design
# ------------------------------------------------------------
st.markdown(
    """
    <style>
    :root {
        --bg: #07090d;
        --panel: #101720;
        --panel-soft: #141d29;
        --border: #263241;
        --text: #f3f6fb;
        --muted: #9aa8ba;
        --accent: #f5b700;
        --green: #2dd4bf;
        --red: #fb7185;
    }

    .stApp {
        background: var(--bg);
        color: var(--text);
    }

    [data-testid="stSidebar"] {
        background: #0b1018;
        border-right: 1px solid var(--border);
    }

    [data-testid="stHeader"] {
        background: rgba(7, 9, 13, 0.85);
    }

    h1, h2, h3 {
        color: var(--text);
        letter-spacing: 0;
    }

    p, label, span {
        color: var(--text);
    }

    .app-title {
        padding: 8px 0 4px 0;
    }

    .app-kicker {
        color: var(--accent);
        font-size: 0.8rem;
        font-weight: 700;
        letter-spacing: 0.08em;
        text-transform: uppercase;
    }

    .app-subtitle {
        color: var(--muted);
        margin-top: -4px;
    }

    div[data-testid="stMetric"] {
        background: linear-gradient(180deg, #121b27 0%, #0d131c 100%);
        border: 1px solid var(--border);
        border-radius: 8px;
        padding: 16px;
        box-shadow: 0 14px 40px rgba(0, 0, 0, 0.24);
    }

    div[data-testid="stMetricLabel"] p {
        color: var(--muted);
        font-size: 0.82rem;
    }

    div[data-testid="stMetricValue"] {
        color: var(--text);
        font-size: 1.7rem;
    }

    .stTabs [data-baseweb="tab-list"] {
        gap: 6px;
        border-bottom: 1px solid var(--border);
    }

    .stTabs [data-baseweb="tab"] {
        background: var(--panel);
        border: 1px solid var(--border);
        border-bottom: 0;
        border-radius: 8px 8px 0 0;
        color: var(--muted);
        padding: 10px 16px;
    }

    .stTabs [aria-selected="true"] {
        color: var(--accent);
        border-color: var(--accent);
    }

    .stButton button,
    .stFormSubmitButton button {
        background: var(--accent);
        color: #07090d;
        border: 0;
        border-radius: 6px;
        font-weight: 800;
        min-height: 38px;
    }

    .stButton button:hover,
    .stFormSubmitButton button:hover {
        background: #ffd15a;
        color: #07090d;
        border: 0;
    }

    [data-testid="stDataFrame"],
    [data-testid="stDataEditor"] {
        border: 1px solid var(--border);
        border-radius: 8px;
        overflow: hidden;
    }

    div[data-baseweb="input"],
    div[data-baseweb="select"] {
        border-radius: 6px;
    }

    .small-note {
        color: var(--muted);
        font-size: 0.88rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ------------------------------------------------------------
# CSV helpers
# ------------------------------------------------------------
def load_csv(file_name, columns):
    """Load a CSV file, or create it if it does not exist yet."""
    try:
        table = pd.read_csv(file_name)
    except FileNotFoundError:
        table = pd.DataFrame(columns=columns)
        table.to_csv(file_name, index=False)

    for column in columns:
        if column not in table.columns:
            table[column] = None

    return table[columns]


def save_csv(table, file_name):
    """Save a table back to its CSV file."""
    table.to_csv(file_name, index=False)


def clean_ticker(ticker):
    """Make ticker symbols consistent, such as aapl becoming AAPL."""
    return str(ticker).strip().upper()


def tables_are_different(first_table, second_table):
    """Check whether two small CSV-style tables are different."""
    first = first_table.reset_index(drop=True).fillna("").astype(str)
    second = second_table.reset_index(drop=True).fillna("").astype(str)
    return not first.equals(second)


def format_money(value):
    """Show money nicely, even when a value is missing."""
    if pd.isna(value):
        return "N/A"
    return f"${value:,.2f}"


def format_percent(value):
    """Show percentages nicely, even when a value is missing."""
    if pd.isna(value):
        return "N/A"
    return f"{value:.2f}%"


def get_finnhub_api_key():
    """Read Finnhub API key from Streamlit Cloud first, then local .env."""
    try:
        api_key = st.secrets.get("FINNHUB_API_KEY")
    except Exception:
        api_key = None

    if api_key:
        return str(api_key)

    return os.getenv("FINNHUB_API_KEY")


# ------------------------------------------------------------
# Portfolio data
# ------------------------------------------------------------
def clean_portfolio(portfolio):
    """Prepare portfolio data before saving or displaying it."""
    portfolio = portfolio.copy()
    portfolio["Ticker"] = portfolio["Ticker"].apply(clean_ticker)
    portfolio["Shares"] = pd.to_numeric(portfolio["Shares"], errors="coerce").fillna(0)
    portfolio = portfolio[(portfolio["Ticker"] != "") & (portfolio["Shares"] > 0)]
    portfolio = portfolio.groupby("Ticker", as_index=False)["Shares"].sum()
    return portfolio.sort_values("Ticker").reset_index(drop=True)


def load_portfolio():
    """Read your portfolio from portfolio.csv."""
    portfolio = load_csv(PORTFOLIO_FILE, ["Ticker", "Shares"])
    return clean_portfolio(portfolio)


def save_portfolio(portfolio):
    """Save portfolio changes automatically."""
    save_csv(clean_portfolio(portfolio), PORTFOLIO_FILE)


def add_stock_to_portfolio(ticker, shares):
    """Add a new stock, or increase shares if it already exists."""
    ticker = clean_ticker(ticker)

    if not ticker or shares <= 0:
        st.warning("Enter a ticker and a share amount above 0.")
        return

    portfolio = load_portfolio()
    new_row = pd.DataFrame([{"Ticker": ticker, "Shares": shares}])
    portfolio = pd.concat([portfolio, new_row], ignore_index=True)
    save_portfolio(portfolio)
    st.success(f"{ticker} was added to your portfolio.")


def delete_stock_from_portfolio(ticker):
    """Remove one stock from the portfolio."""
    ticker = clean_ticker(ticker)
    portfolio = load_portfolio()
    portfolio = portfolio[portfolio["Ticker"] != ticker]
    save_portfolio(portfolio)
    st.success(f"{ticker} was removed from your portfolio.")


# ------------------------------------------------------------
# Stock and market data
# ------------------------------------------------------------
@st.cache_data(ttl=300)
def get_price_history(tickers, period):
    """Download historical prices for one or more tickers."""
    tickers = [clean_ticker(ticker) for ticker in tickers if clean_ticker(ticker)]

    if len(tickers) == 0:
        return pd.DataFrame()

    try:
        prices = yf.download(
            tickers=tickers,
            period=period,
            progress=False,
            auto_adjust=True,
            threads=False,
            timeout=8,
        )
    except Exception:
        return pd.DataFrame()

    if prices.empty:
        return pd.DataFrame()

    if isinstance(prices.columns, pd.MultiIndex):
        prices = prices["Close"]
    elif "Close" in prices.columns:
        prices = prices[["Close"]]
        prices.columns = tickers[:1]

    prices = prices.dropna(axis=1, how="all")
    return prices.dropna(how="all")


@st.cache_data(ttl=300)
def get_current_price(ticker):
    """Get the latest available price for one ticker."""
    prices = get_price_history([ticker], "5d")

    if prices.empty:
        return None

    return float(prices.dropna().iloc[-1, 0])


@st.cache_data(ttl=300)
def get_price_snapshot(ticker):
    """Get latest price, previous close, and daily change."""
    prices = get_price_history([ticker], "5d").dropna()

    if prices.empty:
        return {"Current Price": None, "Change": None, "Change %": None}

    current_price = float(prices.iloc[-1, 0])

    if len(prices) > 1:
        previous_price = float(prices.iloc[-2, 0])
    else:
        previous_price = current_price

    change = current_price - previous_price
    change_percent = 0 if previous_price == 0 else (change / previous_price) * 100

    return {
        "Current Price": current_price,
        "Change": change,
        "Change %": change_percent,
    }


# ------------------------------------------------------------
# Finnhub quote test
# ------------------------------------------------------------
@st.cache_data(ttl=60)
def get_finnhub_quote(ticker):
    """Get a simple stock quote from Finnhub."""
    api_key = get_finnhub_api_key()
    ticker = clean_ticker(ticker)

    if finnhub is None:
        return {
            "error": "finnhub-python is not installed yet. Please run: pip install -r requirements.txt"
        }

    if not api_key:
        return {
            "error": "Finnhub API key is missing. Add FINNHUB_API_KEY in Streamlit secrets, or in your local .env file."
        }

    if not ticker:
        return {"error": "Please enter a ticker symbol."}

    try:
        finnhub_client = finnhub.Client(api_key=api_key)
        quote = finnhub_client.quote(ticker)
    except Exception:
        return {
            "error": "Finnhub could not return quote data right now. Please try again later."
        }

    if not quote or quote.get("c") in (None, 0):
        return {"error": f"No Finnhub quote data was found for {ticker}."}

    return {
        "current price": quote.get("c"),
        "change": quote.get("d"),
        "percent change": quote.get("dp"),
        "high price of the day": quote.get("h"),
        "low price of the day": quote.get("l"),
        "open price": quote.get("o"),
        "previous close": quote.get("pc"),
    }


def add_prices_to_portfolio(portfolio):
    """Add latest price, daily change, and current value to the portfolio."""
    rows = []

    for _, row in portfolio.iterrows():
        snapshot = get_price_snapshot(row["Ticker"])
        current_price = snapshot["Current Price"]
        current_value = None

        if current_price is not None:
            current_value = row["Shares"] * current_price

        rows.append(
            {
                "Ticker": row["Ticker"],
                "Shares": row["Shares"],
                "Current Price": current_price,
                "Change": snapshot["Change"],
                "Change %": snapshot["Change %"],
                "Current Value": current_value,
            }
        )

    return pd.DataFrame(rows)


def find_tickers_without_prices(portfolio_with_prices):
    """Find portfolio tickers that may be invalid or unavailable."""
    if portfolio_with_prices.empty:
        return []

    missing_prices = portfolio_with_prices["Current Price"].isna()
    return portfolio_with_prices.loc[missing_prices, "Ticker"].tolist()


# ------------------------------------------------------------
# Chart helpers
# ------------------------------------------------------------
def style_chart(fig):
    """Apply the same professional chart style everywhere."""
    fig.update_layout(
        template=CHART_TEMPLATE,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"color": "#f3f6fb"},
        margin={"l": 20, "r": 20, "t": 50, "b": 20},
        legend={"orientation": "h", "y": 1.08},
    )
    fig.update_xaxes(gridcolor="#1f2937", zerolinecolor="#334155")
    fig.update_yaxes(gridcolor="#1f2937", zerolinecolor="#334155")
    return fig


def show_price_chart(price_data, title):
    """Show a professional multi-line price chart."""
    chart_data = price_data.reset_index().melt(
        id_vars=price_data.index.name or "Date",
        var_name="Ticker",
        value_name="Price",
    )
    date_column = chart_data.columns[0]
    fig = px.line(
        chart_data,
        x=date_column,
        y="Price",
        color="Ticker",
        title=title,
        template=CHART_TEMPLATE,
    )
    st.plotly_chart(style_chart(fig), width="stretch")


def show_normalized_chart(price_data):
    """Show each stock's performance starting from 100."""
    price_data = price_data.dropna(axis=1, how="all").ffill().bfill().dropna(how="all")

    if price_data.empty:
        st.info("Not enough chart data found yet.")
        return

    normalized = price_data / price_data.iloc[0] * 100
    chart_data = normalized.reset_index().melt(
        id_vars=normalized.index.name or "Date",
        var_name="Ticker",
        value_name="Performance",
    )
    date_column = chart_data.columns[0]
    fig = px.line(
        chart_data,
        x=date_column,
        y="Performance",
        color="Ticker",
        title="Performance Comparison",
        template=CHART_TEMPLATE,
    )
    fig.update_yaxes(title="Starting value = 100")
    st.plotly_chart(style_chart(fig), width="stretch")


def show_allocation_chart(portfolio_with_prices):
    """Show portfolio allocation as a donut chart."""
    allocation = portfolio_with_prices[["Ticker", "Current Value"]].dropna()

    if allocation.empty:
        st.info("No allocation data yet.")
        return

    fig = px.pie(
        allocation,
        names="Ticker",
        values="Current Value",
        hole=0.55,
        title="Portfolio Allocation",
        template=CHART_TEMPLATE,
    )
    fig.update_traces(textposition="inside", textinfo="percent+label")
    st.plotly_chart(style_chart(fig), width="stretch")


def show_value_bar_chart(portfolio_with_prices):
    """Show position sizes as a sorted bar chart."""
    values = portfolio_with_prices[["Ticker", "Current Value"]].dropna()

    if values.empty:
        st.info("No position value data yet.")
        return

    values = values.sort_values("Current Value", ascending=True)
    fig = px.bar(
        values,
        x="Current Value",
        y="Ticker",
        orientation="h",
        title="Position Value",
        template=CHART_TEMPLATE,
    )
    st.plotly_chart(style_chart(fig), width="stretch")


# ------------------------------------------------------------
# Macroeconomic data
# ------------------------------------------------------------
def get_macro_items():
    """Simple market indicators from Yahoo Finance."""
    return {
        "S&P 500": "^GSPC",
        "Nasdaq Composite": "^IXIC",
        "Dow Jones": "^DJI",
        "10Y Treasury Yield": "^TNX",
        "US Dollar Index": "DX-Y.NYB",
        "Oil": "CL=F",
        "Gold": "GC=F",
        "Bitcoin": "BTC-USD",
    }


def get_macro_data():
    """Build a small macro market table."""
    rows = []

    for name, ticker in get_macro_items().items():
        snapshot = get_price_snapshot(ticker)
        rows.append(
            {
                "Market": name,
                "Ticker": ticker,
                "Latest": snapshot["Current Price"],
                "Change": snapshot["Change"],
                "Change %": snapshot["Change %"],
            }
        )

    return pd.DataFrame(rows)


# ------------------------------------------------------------
# Watchlist
# ------------------------------------------------------------
def clean_watchlist(watchlist):
    """Prepare watchlist data before saving or displaying it."""
    watchlist = watchlist.copy()
    watchlist["Ticker"] = watchlist["Ticker"].apply(clean_ticker)
    watchlist = watchlist[watchlist["Ticker"] != ""].drop_duplicates()
    return watchlist.sort_values("Ticker").reset_index(drop=True)


def load_watchlist():
    """Read the watchlist from watchlist.csv."""
    watchlist = load_csv(WATCHLIST_FILE, ["Ticker"])
    return clean_watchlist(watchlist)


def save_watchlist(watchlist):
    """Save watchlist changes automatically."""
    save_csv(clean_watchlist(watchlist), WATCHLIST_FILE)


def add_stock_to_watchlist(ticker):
    """Add one ticker to the watchlist."""
    ticker = clean_ticker(ticker)

    if not ticker:
        st.warning("Enter a ticker.")
        return

    watchlist = load_watchlist()
    new_row = pd.DataFrame([{"Ticker": ticker}])
    watchlist = pd.concat([watchlist, new_row], ignore_index=True)
    save_watchlist(watchlist)
    st.success(f"{ticker} was added to your watchlist.")


def delete_stock_from_watchlist(ticker):
    """Remove one ticker from the watchlist."""
    ticker = clean_ticker(ticker)
    watchlist = load_watchlist()
    watchlist = watchlist[watchlist["Ticker"] != ticker]
    save_watchlist(watchlist)
    st.success(f"{ticker} was removed from your watchlist.")


def add_prices_to_watchlist(watchlist):
    """Add latest prices and daily changes to the watchlist."""
    rows = []

    for _, row in watchlist.iterrows():
        snapshot = get_price_snapshot(row["Ticker"])
        rows.append(
            {
                "Ticker": row["Ticker"],
                "Current Price": snapshot["Current Price"],
                "Change": snapshot["Change"],
                "Change %": snapshot["Change %"],
            }
        )

    return pd.DataFrame(rows)


# ------------------------------------------------------------
# Alerts
# ------------------------------------------------------------
def clean_alerts(alerts):
    """Prepare alert data before saving or displaying it."""
    alerts = alerts.copy()
    alerts["Ticker"] = alerts["Ticker"].apply(clean_ticker)
    alerts["Direction"] = alerts["Direction"].fillna("Above")
    alerts["Target Price"] = pd.to_numeric(alerts["Target Price"], errors="coerce")
    alerts = alerts[(alerts["Ticker"] != "") & alerts["Target Price"].notna()]
    alerts = alerts[alerts["Target Price"] > 0]
    return alerts.reset_index(drop=True)


def load_alerts():
    """Read price alerts from alerts.csv."""
    alerts = load_csv(ALERTS_FILE, ["Ticker", "Direction", "Target Price"])
    return clean_alerts(alerts)


def save_alerts(alerts):
    """Save alert changes automatically."""
    save_csv(clean_alerts(alerts), ALERTS_FILE)


def add_alert(ticker, direction, target_price):
    """Add a simple price alert."""
    ticker = clean_ticker(ticker)

    if not ticker or target_price <= 0:
        st.warning("Enter a ticker and a target price above 0.")
        return

    alerts = load_alerts()
    new_alert = pd.DataFrame(
        [{"Ticker": ticker, "Direction": direction, "Target Price": target_price}]
    )
    alerts = pd.concat([alerts, new_alert], ignore_index=True)
    save_alerts(alerts)
    st.success(f"Alert saved for {ticker}.")


def delete_alert(row_number):
    """Delete one alert by row number."""
    alerts = load_alerts()
    alerts = alerts.drop(index=row_number).reset_index(drop=True)
    save_alerts(alerts)
    st.success("Alert deleted.")


def check_alert(row):
    """Check whether one alert is active right now."""
    current_price = get_current_price(row["Ticker"])

    if current_price is None:
        return "No price found"

    if row["Direction"] == "Above" and current_price >= row["Target Price"]:
        return f"Triggered at {format_money(current_price)}"

    if row["Direction"] == "Below" and current_price <= row["Target Price"]:
        return f"Triggered at {format_money(current_price)}"

    return f"Waiting. Current price: {format_money(current_price)}"


# ------------------------------------------------------------
# News
# ------------------------------------------------------------
def format_yfinance_publish_time(timestamp):
    """Turn a yfinance timestamp into readable text."""
    if not timestamp:
        return ""

    try:
        return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return ""


def read_yfinance_news_item(item):
    """Read one yfinance news item, even if yfinance changes its shape."""
    if not item:
        return None

    content = item.get("content") or {}
    click_url = content.get("clickThroughUrl") or {}
    canonical_url = content.get("canonicalUrl") or {}
    provider = content.get("provider") or {}

    title = item.get("title") or content.get("title") or "Untitled article"
    link = item.get("link") or click_url.get("url", "")
    link = link or canonical_url.get("url", "")
    source = item.get("publisher") or provider.get("displayName", "")
    published = item.get("providerPublishTime") or content.get("pubDate")

    if isinstance(published, int):
        published = format_yfinance_publish_time(published)

    return {
        "title": title,
        "link": link,
        "published": published or "",
        "source": source,
    }


def get_yfinance_news_fallback(ticker, limit=5):
    """Use yfinance news if the Yahoo RSS feed fails."""
    try:
        news_items = yf.Ticker(ticker).news or []
    except Exception as error:
        return [], f"yfinance fallback failed: {error}"

    if not news_items:
        return [], "yfinance fallback returned no news."

    cleaned_news = []

    for item in news_items[:limit]:
        cleaned_item = read_yfinance_news_item(item)

        if cleaned_item:
            cleaned_news.append(cleaned_item)

    if not cleaned_news:
        return [], "yfinance fallback returned news, but the items were empty."

    return cleaned_news, ""


@st.cache_data(ttl=300)
def get_yahoo_finance_news(ticker, limit=5):
    """Read Yahoo Finance RSS news for one ticker, with yfinance fallback."""
    ticker = clean_ticker(ticker)

    if not ticker:
        return []

    encoded_ticker = quote(ticker, safe="")
    rss_url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={encoded_ticker}&region=US&lang=en-US"

    try:
        feed = feedparser.parse(rss_url)
    except Exception as error:
        feed = None
        rss_error = f"RSS request failed: {error}"
    else:
        rss_error = ""

    if feed and feed.get("bozo"):
        rss_error = f"RSS parse error: {feed.get('bozo_exception')}"

    if feed and not feed.get("bozo"):
        news_items = []

        for item in feed.entries[:limit]:
            source = ""

            if item.get("source"):
                source = item.source.get("title", "")

            news_items.append(
                {
                    "title": item.get("title", "Untitled article"),
                    "link": item.get("link", ""),
                    "published": item.get("published", ""),
                    "source": source,
                }
            )

        if news_items:
            return news_items

        rss_error = f"RSS feed returned no news for {ticker}."

    fallback_news, fallback_error = get_yfinance_news_fallback(ticker, limit)

    if fallback_news:
        fallback_news.insert(
            0,
            {
                "notice": f"RSS had a problem for {ticker}, so this uses yfinance news instead.",
                "details": rss_error,
            },
        )
        return fallback_news

    return [
        {
            "error": f"No news found for {ticker}.",
            "details": f"{rss_error} {fallback_error}".strip(),
        }
    ]


@st.cache_data(ttl=300)
def get_market_news():
    """Read general Yahoo Finance market news."""
    feed = feedparser.parse("https://finance.yahoo.com/news/rssindex")
    return feed.entries[:NEWS_LIMIT]


def show_news_items(news_items):
    """Display news headlines in a clean list."""
    if not news_items:
        st.info("No news found right now.")
        return

    for item in news_items:
        if not item:
            continue

        if item.get("notice"):
            continue

        if item.get("error"):
            st.error(item["error"])
            if item.get("details"):
                st.caption(item["details"])
            continue

        title = item.get("title", "Untitled article")
        link = item.get("link", "")
        published = item.get("published", "")
        source = item.get("source", "")

        if isinstance(source, dict):
            source = source.get("title", "")

        if link:
            st.markdown(f"**[{title}]({link})**")
        else:
            st.markdown(f"**{title}**")

        details = " | ".join(detail for detail in [published, source] if detail)
        if details:
            st.caption(details)

        st.divider()


# ------------------------------------------------------------
# Sidebar actions
# ------------------------------------------------------------
st.sidebar.title("Actions")

with st.sidebar.form("add_portfolio_stock"):
    st.subheader("Add Stock")
    new_ticker = st.text_input("Ticker", placeholder="AAPL")
    new_shares = st.number_input("Shares", min_value=0.0, step=1.0)

    if st.form_submit_button("Add to Portfolio"):
        add_stock_to_portfolio(new_ticker, new_shares)
        st.cache_data.clear()
        st.rerun()

portfolio_for_delete = load_portfolio()
if not portfolio_for_delete.empty:
    delete_ticker = st.sidebar.selectbox(
        "Delete portfolio stock",
        portfolio_for_delete["Ticker"],
    )

    if st.sidebar.button("Delete from Portfolio"):
        delete_stock_from_portfolio(delete_ticker)
        st.cache_data.clear()
        st.rerun()

with st.sidebar.form("add_watchlist_stock"):
    st.subheader("Add Watchlist")
    watchlist_ticker = st.text_input("Watchlist ticker", placeholder="NVDA")

    if st.form_submit_button("Add to Watchlist"):
        add_stock_to_watchlist(watchlist_ticker)
        st.cache_data.clear()
        st.rerun()

watchlist_for_delete = load_watchlist()
if not watchlist_for_delete.empty:
    watchlist_delete_ticker = st.sidebar.selectbox(
        "Delete watchlist stock",
        watchlist_for_delete["Ticker"],
    )

    if st.sidebar.button("Delete from Watchlist"):
        delete_stock_from_watchlist(watchlist_delete_ticker)
        st.cache_data.clear()
        st.rerun()

with st.sidebar.form("add_price_alert"):
    st.subheader("Add Alert")
    alert_ticker = st.text_input("Alert ticker", placeholder="MSFT")
    alert_direction = st.selectbox("Alert when price is", ["Above", "Below"])
    alert_price = st.number_input("Target price", min_value=0.0, step=1.0)

    if st.form_submit_button("Add Alert"):
        add_alert(alert_ticker, alert_direction, alert_price)
        st.cache_data.clear()
        st.rerun()


# ------------------------------------------------------------
# App title
# ------------------------------------------------------------
st.markdown(
    """
    <div class="app-title">
        <div class="app-kicker">Live Market Workspace</div>
        <h1>Investment Dashboard</h1>
        <p class="app-subtitle">
            Portfolio tracking, market context, news, watchlist, and alerts in one place.
        </p>
    </div>
    """,
    unsafe_allow_html=True,
)


# ------------------------------------------------------------
# Load main data
# ------------------------------------------------------------
portfolio = load_portfolio()
portfolio_with_prices = add_prices_to_portfolio(portfolio)
watchlist = load_watchlist()
alerts = load_alerts()

total_value = portfolio_with_prices["Current Value"].sum()
number_of_stocks = len(portfolio_with_prices)
largest_position = portfolio_with_prices.sort_values(
    "Current Value",
    ascending=False,
).head(1)

triggered_alerts = 0
if not alerts.empty:
    triggered_alerts = alerts.apply(check_alert, axis=1).str.contains("Triggered").sum()


# ------------------------------------------------------------
# Top dashboard numbers
# ------------------------------------------------------------
metric_1, metric_2, metric_3, metric_4 = st.columns(4)

with metric_1:
    st.metric("Portfolio Value", format_money(total_value))

with metric_2:
    st.metric("Holdings", number_of_stocks)

with metric_3:
    if largest_position.empty:
        st.metric("Largest Position", "None")
    else:
        ticker = largest_position["Ticker"].iloc[0]
        value = largest_position["Current Value"].iloc[0]
        st.metric("Largest Position", f"{ticker} {format_money(value)}")

with metric_4:
    st.metric("Active Alerts", int(triggered_alerts))

tickers_without_prices = find_tickers_without_prices(portfolio_with_prices)

if tickers_without_prices:
    st.warning(
        "These portfolio tickers may be invalid or unavailable from Yahoo Finance: "
        + ", ".join(tickers_without_prices)
        + ". The app will keep running."
    )


# ------------------------------------------------------------
# Main pages
# ------------------------------------------------------------
(
    portfolio_tab,
    charts_tab,
    macro_tab,
    news_tab,
    watchlist_tab,
    alerts_tab,
    finnhub_tab,
) = st.tabs(
    [
        "Portfolio",
        "Charts",
        "Macro Market",
        "Latest News",
        "Watchlist",
        "Alerts",
        "Finnhub Test",
    ]
)


# ------------------------------------------------------------
# Portfolio page
# ------------------------------------------------------------
with portfolio_tab:
    st.subheader("Portfolio")
    st.caption("Edit tickers or share counts here. Changes save automatically.")

    edited_portfolio = st.data_editor(
        portfolio,
        width="stretch",
        hide_index=True,
        num_rows="dynamic",
        key="portfolio_editor",
    )

    cleaned_edited_portfolio = clean_portfolio(edited_portfolio)
    if tables_are_different(cleaned_edited_portfolio, portfolio):
        save_portfolio(cleaned_edited_portfolio)
        st.cache_data.clear()
        st.success("Portfolio saved automatically.")
        st.rerun()

    st.subheader("Live Positions")
    st.dataframe(
        portfolio_with_prices,
        width="stretch",
        hide_index=True,
        column_config={
            "Current Price": st.column_config.NumberColumn(format="$%.2f"),
            "Change": st.column_config.NumberColumn(format="$%.2f"),
            "Change %": st.column_config.NumberColumn(format="%.2f%%"),
            "Current Value": st.column_config.NumberColumn(format="$%.2f"),
        },
    )

    left_chart, right_chart = st.columns(2)
    with left_chart:
        show_allocation_chart(portfolio_with_prices)
    with right_chart:
        show_value_bar_chart(portfolio_with_prices)

    st.subheader("Stock Detail")

    if portfolio.empty:
        st.info("Add a stock to your portfolio to see stock news.")
    else:
        detail_ticker = st.selectbox(
            "Choose a stock for latest news",
            portfolio["Ticker"],
            key="stock_detail_news_ticker",
        )
        show_news_items(get_yahoo_finance_news(detail_ticker, limit=5))


# ------------------------------------------------------------
# Charts page
# ------------------------------------------------------------
with charts_tab:
    st.subheader("Better Charts")

    chart_period = st.selectbox(
        "Chart period",
        ["1mo", "3mo", "6mo", "1y", "2y", "5y"],
        index=2,
    )

    chart_data = get_price_history(portfolio["Ticker"], chart_period)

    if chart_data.empty:
        st.info("Add stocks to your portfolio to see charts.")
    else:
        show_price_chart(chart_data, "Portfolio Price History")
        show_normalized_chart(chart_data.dropna())


# ------------------------------------------------------------
# Macro market page
# ------------------------------------------------------------
with macro_tab:
    st.subheader("Macro Market")
    macro_data = get_macro_data()

    st.dataframe(
        macro_data,
        width="stretch",
        hide_index=True,
        column_config={
            "Latest": st.column_config.NumberColumn(format="%.2f"),
            "Change": st.column_config.NumberColumn(format="%.2f"),
            "Change %": st.column_config.NumberColumn(format="%.2f%%"),
        },
    )

    selected_macro = st.selectbox("Macro chart", macro_data["Market"])
    selected_macro_ticker = macro_data.loc[
        macro_data["Market"] == selected_macro,
        "Ticker",
    ].iloc[0]
    macro_chart_data = get_price_history([selected_macro_ticker], "1y")

    if macro_chart_data.empty:
        st.info("No macro chart data found.")
    else:
        show_price_chart(macro_chart_data, f"{selected_macro} - 1 Year")


# ------------------------------------------------------------
# Latest news page
# ------------------------------------------------------------
with news_tab:
    st.subheader("Latest News")

    news_mode = st.radio(
        "News source",
        ["Market News", "News by Portfolio Ticker"],
        horizontal=True,
    )

    if news_mode == "Market News":
        show_news_items(get_market_news())
    elif portfolio.empty:
        st.info("Add a stock to your portfolio first.")
    else:
        for ticker in portfolio["Ticker"]:
            with st.expander(f"{ticker} news", expanded=True):
                show_news_items(get_yahoo_finance_news(ticker, limit=5))


# ------------------------------------------------------------
# Watchlist page
# ------------------------------------------------------------
with watchlist_tab:
    st.subheader("Watchlist")
    st.caption("Edit this table directly. Changes save automatically.")

    edited_watchlist = st.data_editor(
        watchlist,
        width="stretch",
        hide_index=True,
        num_rows="dynamic",
        key="watchlist_editor",
    )

    cleaned_watchlist = clean_watchlist(edited_watchlist)
    if tables_are_different(cleaned_watchlist, watchlist):
        save_watchlist(cleaned_watchlist)
        st.cache_data.clear()
        st.success("Watchlist saved automatically.")
        st.rerun()

    if watchlist.empty:
        st.info("Your watchlist is empty.")
    else:
        watchlist_prices = add_prices_to_watchlist(watchlist)
        st.dataframe(
            watchlist_prices,
            width="stretch",
            hide_index=True,
            column_config={
                "Current Price": st.column_config.NumberColumn(format="$%.2f"),
                "Change": st.column_config.NumberColumn(format="$%.2f"),
                "Change %": st.column_config.NumberColumn(format="%.2f%%"),
            },
        )

        watchlist_chart_data = get_price_history(watchlist["Ticker"], DEFAULT_CHART_PERIOD)
        if not watchlist_chart_data.empty:
            show_normalized_chart(watchlist_chart_data.dropna())


# ------------------------------------------------------------
# Alerts page
# ------------------------------------------------------------
with alerts_tab:
    st.subheader("Alerts")
    st.caption("Edit alert rows here. Changes save automatically.")

    edited_alerts = st.data_editor(
        alerts,
        width="stretch",
        hide_index=True,
        num_rows="dynamic",
        key="alerts_editor",
        column_config={
            "Direction": st.column_config.SelectboxColumn(
                options=["Above", "Below"],
            )
        },
    )

    cleaned_alerts = clean_alerts(edited_alerts)
    if tables_are_different(cleaned_alerts, alerts):
        save_alerts(cleaned_alerts)
        st.cache_data.clear()
        st.success("Alerts saved automatically.")
        st.rerun()

    if alerts.empty:
        st.info("No alerts yet.")
    else:
        alert_status = alerts.copy()
        alert_status["Status"] = alert_status.apply(check_alert, axis=1)
        st.dataframe(
            alert_status,
            width="stretch",
            hide_index=True,
            column_config={
                "Target Price": st.column_config.NumberColumn(format="$%.2f"),
            },
        )

        alert_choices = [
            f"{index}: {row['Ticker']} {row['Direction']} {format_money(row['Target Price'])}"
            for index, row in alerts.iterrows()
        ]
        selected_alert = st.selectbox("Delete alert", alert_choices)

        if st.button("Delete Selected Alert"):
            delete_alert(int(selected_alert.split(":")[0]))
            st.cache_data.clear()
            st.rerun()


# ------------------------------------------------------------
# Finnhub test page
# ------------------------------------------------------------
with finnhub_tab:
    st.subheader("Finnhub Test")
    st.caption("Type a ticker to test Finnhub quote data without removing yfinance.")

    finnhub_ticker = st.text_input(
        "Ticker",
        value="AAPL",
        placeholder="AAPL",
        key="finnhub_test_ticker",
    )

    quote_data = get_finnhub_quote(finnhub_ticker)

    if "error" in quote_data:
        st.error(quote_data["error"])
    else:
        metric_1, metric_2, metric_3 = st.columns(3)

        with metric_1:
            st.metric(
                "Current Price",
                format_money(quote_data["current price"]),
                format_money(quote_data["change"]),
            )

        with metric_2:
            st.metric(
                "Percent Change",
                format_percent(quote_data["percent change"]),
            )

        with metric_3:
            st.metric(
                "Previous Close",
                format_money(quote_data["previous close"]),
            )

        quote_table = pd.DataFrame(
            [
                {"Field": "Current Price", "Value": quote_data["current price"]},
                {"Field": "Change", "Value": quote_data["change"]},
                {"Field": "Percent Change", "Value": quote_data["percent change"]},
                {
                    "Field": "High Price of the Day",
                    "Value": quote_data["high price of the day"],
                },
                {
                    "Field": "Low Price of the Day",
                    "Value": quote_data["low price of the day"],
                },
                {"Field": "Open Price", "Value": quote_data["open price"]},
                {"Field": "Previous Close", "Value": quote_data["previous close"]},
            ]
        )

        st.dataframe(
            quote_table,
            width="stretch",
            hide_index=True,
            column_config={
                "Value": st.column_config.NumberColumn(format="%.2f"),
            },
        )
