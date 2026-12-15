from datetime import date, datetime
import hashlib
import html as html_lib
import os
import time
import pandas as pd
import streamlit as st
import yfinance as yf

# Seiteneinstellungen
st.set_page_config(
    layout="wide", page_title="VisionDZ - Terminal", page_icon="▪"
)

REFRESH_INTERVAL_SEC = 3600  # 1 Stunde

# --- MINIMALISTISCHES, KANTIGES TERMINAL STYLING (NUR DEZENTE #FFFF00-AKZENTE) ---
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Space+Grotesk:wght@600;700&display=swap');

    html, body, [class*="css"], .stApp {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
        background-color: #090b0e !important;
        color: #e6edf3 !important;
    }

    * {
        border-radius: 0px !important;
    }

    .block-container {
        padding-top: 3.2rem;
        padding-bottom: 2rem;
        padding-left: 1.5rem;
        padding-right: 1.5rem;
        background-color: #090b0e;
    }

    [data-testid="stVerticalBlockBorderWrapper"],
    [data-testid="stDataFrame"],
    .stTextInput input,
    .stButton > button {
        border-radius: 0px !important;
    }

    [data-testid="stVerticalBlockBorderWrapper"] {
        border: 1px solid #21262d !important;
        background-color: #0c0f14 !important;
    }

    .stButton > button {
        border: 1px solid #30363d !important;
        color: #e6edf3 !important;
        background-color: #0c0f14 !important;
        font-weight: 600 !important;
        letter-spacing: 0.05em !important;
        text-transform: uppercase !important;
        font-size: 0.7rem !important;
    }
    .stButton > button:hover {
        border-color: #FFFF00 !important;
        color: #FFFF00 !important;
    }

    .terminal-header {
        font-family: 'Space Grotesk', 'Inter', sans-serif !important;
        font-size: 1.2rem;
        font-weight: 700;
        color: #f0f6fc;
        letter-spacing: 0.14em;
        text-transform: uppercase;
        margin: 0;
        line-height: 1.2;
    }
    .terminal-accent {
        color: #FFFF00;
    }

    .section-header {
        font-family: 'Space Grotesk', 'Inter', sans-serif !important;
        font-size: 0.76rem;
        font-weight: 700;
        color: #e6edf3;
        text-transform: uppercase;
        letter-spacing: 0.12em;
        margin-top: 1.2rem;
        margin-bottom: 0.5rem;
        border-bottom: 1px solid #21262d;
        border-left: 3px solid #FFFF00;
        padding-left: 8px;
        padding-bottom: 4px;
    }

    .box-title {
        font-family: 'Space Grotesk', 'Inter', sans-serif !important;
        font-size: 0.72rem;
        font-weight: 700;
        color: #c9d1d9;
        text-transform: uppercase;
        letter-spacing: 0.1em;
        margin-bottom: 10px;
        border-bottom: 1px solid #21262d;
        padding-bottom: 5px;
    }

    .t-card {
        background-color: #090b0e;
        border: 1px solid #1e232a;
        border-left: 2px solid #FFFF00;
        padding: 6px 8px;
        margin-bottom: 6px;
    }

    .t-title {
        font-size: 0.74rem;
        font-weight: 600;
        color: #f0f6fc;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        line-height: 1.2;
        margin-bottom: 3px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 6px;
    }

    .t-tv-link {
        color: #FFFF00 !important;
        text-decoration: none;
        font-size: 0.64rem;
        font-weight: 700;
        letter-spacing: 0.06em;
        border: 1px solid rgba(255, 255, 0, 0.45);
        padding: 0px 4px;
    }
    .t-tv-link:hover {
        border-color: #FFFF00;
        background-color: rgba(255, 255, 0, 0.12);
    }

    .t-value {
        font-size: 0.78rem;
        font-weight: 600;
        color: #e6edf3;
    }

    .t-sub {
        font-size: 0.65rem;
        color: #FFFF00;
        margin-top: 2px;
        letter-spacing: 0.03em;
    }

    .t-pos {
        color: #3fb950;
        font-weight: 700;
        font-size: 0.7rem;
    }

    .t-neg {
        color: #f85149;
        font-weight: 700;
        font-size: 0.7rem;
    }

    .ampel-badge {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 4px 10px;
        font-size: 0.68rem;
        font-weight: 700;
        letter-spacing: 0.06em;
        text-transform: uppercase;
    }

    .ampel-green {
        background-color: rgba(63, 185, 80, 0.1);
        border: 1px solid #3fb950;
        color: #3fb950;
    }

    .ampel-yellow {
        background-color: rgba(255, 255, 0, 0.08);
        border: 1px solid #FFFF00;
        color: #FFFF00;
    }

    .bar-row {
        margin-bottom: 8px;
    }
    .bar-meta {
        display: flex;
        justify-content: space-between;
        font-size: 0.72rem;
        margin-bottom: 3px;
        color: #e6edf3;
    }
    .bar-label {
        font-weight: 600;
        letter-spacing: 0.02em;
    }
    .bar-val {
        font-weight: 700;
        color: #FFFF00;
    }
    .bar-track {
        width: 100%;
        height: 7px;
        background-color: #141820;
        border: 1px solid #21262d;
    }
    .bar-fill {
        height: 100%;
        background-color: #FFFF00;
    }

    .winner-title {
        color: #3fb950;
        font-weight: 700;
        font-size: 0.74rem;
        letter-spacing: 0.08em;
        text-transform: uppercase;
        border-bottom: 1px solid #3fb950;
        padding-bottom: 3px;
        margin-bottom: 6px;
    }

    .loser-title {
        color: #f85149;
        font-weight: 700;
        font-size: 0.74rem;
        letter-spacing: 0.08em;
        text-transform: uppercase;
        border-bottom: 1px solid #f85149;
        padding-bottom: 3px;
        margin-bottom: 6px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def _get_app_password() -> str:
    try:
        return str(st.secrets["APP_PASSWORD"])
    except Exception:
        return str(os.environ.get("APP_PASSWORD", ""))


def _auth_token(pw: str) -> str:
    return hashlib.sha256(f"visiondz::{pw}".encode("utf-8")).hexdigest()[:24]


def _get_supabase_client():
    url, key = None, None
    try:
        url = st.secrets["SUPABASE_URL"]
        key = st.secrets["SUPABASE_KEY"]
    except Exception:
        pass
    if not url:
        url = os.environ.get("SUPABASE_URL")
    if not key:
        key = os.environ.get("SUPABASE_KEY")
    from supabase import create_client

    return create_client(url, key)


def check_password():
    app_password = _get_app_password()
    expected_token = _auth_token(app_password) if app_password else ""

    if "password_correct" not in st.session_state:
        st.session_state.password_correct = False

    qp_auth = st.query_params.get("auth")
    if (
        not st.session_state.password_correct
        and expected_token
        and qp_auth == expected_token
    ):
        st.session_state.password_correct = True

    if st.session_state.password_correct:
        return True

    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.markdown(
            "<div class='terminal-header' style='margin-bottom: 12px;'>VISIONDZ <span class='terminal-accent'>//</span> LOGIN</div>",
            unsafe_allow_html=True,
        )
        input_pw = st.text_input(
            "Passwort:", type="password", key="login_password_input"
        )
        if st.button("Anmelden", use_container_width=True):
            if app_password and input_pw == app_password:
                st.session_state.password_correct = True
                st.query_params["auth"] = expected_token
                st.rerun()
            else:
                st.error("Passwort falsch.")
    return False


def tv_url(symbol_or_tv: str) -> str:
    s = str(symbol_or_tv or "").strip()
    if not s:
        return ""
    return f"https://www.tradingview.com/chart/?symbol={s}"


def render_card(
    title, value, pct=None, unit="", ath_gap=None, tv_symbol=""
):
    pct_html = ""
    if pct is not None:
        cls = "t-pos" if pct >= 0 else "t-neg"
        sign = "+" if pct > 0 else ""
        pct_html = f'<span class="{cls}">{sign}{pct:.2f}%</span>'

    link_html = ""
    if tv_symbol:
        link_html = (
            f'<a class="t-tv-link" href="{tv_url(tv_symbol)}" target="_blank">TV</a>'
        )

    ath_html = ""
    if ath_gap is not None and pd.notna(ath_gap):
        ath_html = f'<div class="t-sub">GAP ATH: {ath_gap:+.1f}%</div>'

    html = f"""
        <div class="t-card">
            <div class="t-title"><span>{html_lib.escape(str(title))}</span>{link_html}</div>
            <div style="display: flex; justify-content: space-between; align-items: baseline;">
                <span class="t-value">{value} {unit}</span>
                {pct_html}
            </div>
            {ath_html}
        </div>
    """
    st.markdown(html, unsafe_allow_html=True)


def render_subcat_ath_bars(df_subcat: pd.DataFrame):
    """Rendert ein kantiges HTML/CSS-Balkendiagramm ohne Vega-Lite JS."""
    if df_subcat.empty:
        st.info("Keine Unterkategorie-ATH-Daten verfügbar.")
        return

    df_plot = df_subcat.head(12).copy()
    max_abs_gap = max(float(df_plot["avg_ath_gap"].abs().max()), 1.0)

    bars_html = []
    for _, r in df_plot.iterrows():
        label = html_lib.escape(str(r["unterkategorie"]))
        gap = float(r["avg_ath_gap"])
        cnt = int(r["count"])
        width_pct = min(100.0, max(2.0, (abs(gap) / max_abs_gap) * 100.0))
        bars_html.append(
            f"""
            <div class="bar-row">
                <div class="bar-meta">
                    <span class="bar-label">{label} <span style="color:#8b949e; font-weight:400;">({cnt})</span></span>
                    <span class="bar-val">{gap:+.1f}%</span>
                </div>
                <div class="bar-track">
                    <div class="bar-fill" style="width: {width_pct:.1f}%;"></div>
                </div>
            </div>
            """
        )
    st.markdown("".join(bars_html), unsafe_allow_html=True)


@st.cache_data(ttl=REFRESH_INTERVAL_SEC)
def get_macro_commodities(_cache_bust: int = 0):
    items = [
        ("Gold", "GC=F", "TVC:GOLD", "$", True),
        ("Silber", "SI=F", "TVC:SILVER", "$", True),
        ("Kupfer", "HG=F", "CAPITALCOM:COPPER", "$", True),
        ("Rohöl (WTI)", "CL=F", "TVC:USOIL", "$", True),
        ("US 10Y Zins", "^TNX", "TVC:US10Y", "%", False),
        ("Bitcoin", "BTC-USD", "BINANCE:BTCUSDT", "$", True),
    ]
    results = {}
    for name, symbol, tv_sym, unit, show_ath in items:
        try:
            df = yf.download(
                symbol, period="1y", interval="1d", progress=False
            )
            if not df.empty and "Close" in df.columns:
                close_series = df["Close"].dropna()
                if isinstance(close_series, pd.DataFrame):
                    close_series = close_series.iloc[:, 0]
                if len(close_series) >= 2:
                    current = float(close_series.iloc[-1])
                    prev = float(close_series.iloc[-2])
                    high_1y = float(close_series.max())
                    ath_gap = (
                        ((current - high_1y) / high_1y) * 100.0
                        if (show_ath and high_1y > 0)
                        else None
                    )
                    results[name] = {
                        "price": current,
                        "pct": ((current - prev) / prev) * 100.0,
                        "unit": unit,
                        "ath_gap": ath_gap,
                        "tv": tv_sym,
                    }
                    continue
        except Exception:
            pass
        results[name] = {
            "price": 0.0,
            "pct": 0.0,
            "unit": unit,
            "ath_gap": None,
            "tv": tv_sym,
        }
    return results


@st.cache_data(ttl=REFRESH_INTERVAL_SEC)
def get_index_performance(_cache_bust: int = 0):
    indices = [
        ("S&P 500", "^GSPC", "SPX:SPX"),
        ("Nasdaq 100", "^NDX", "NASDAQ:NDX"),
        ("DAX", "^GDAXI", "XETR:DAX"),
        ("Euro Stoxx 50", "^STOXX50E", "STOXX:SX5E"),
        ("Dow Jones", "^DJI", "DJ:DJI"),
        ("Russell 2000", "^RUT", "TVC:RUT"),
        ("Nikkei 225", "^N225", "TVC:NI225"),
        ("KOSPI", "^KS11", "KRX:KOSPI"),
    ]
    results = {}
    symbols = [x[1] for x in indices]
    try:
        data = yf.download(
            symbols,
            period="2d",
            group_by="ticker",
            progress=False,
            multi_level_index=False,
        )
    except Exception:
        data = yf.download(
            symbols, period="2d", group_by="ticker", progress=False
        )

    for name, symbol, tv_sym in indices:
        try:
            if isinstance(data.columns, pd.MultiIndex):
                df_idx = data[symbol]
            else:
                df_idx = data

            close_series = (
                df_idx["Close"][symbol]
                if symbol in df_idx.columns
                else df_idx["Close"]
            )
            close_series = close_series.dropna()

            if len(close_series) >= 2:
                current = float(close_series.iloc[-1])
                prev = float(close_series.iloc[-2])
                results[name] = {
                    "price": current,
                    "pct": ((current - prev) / prev) * 100.0,
                    "tv": tv_sym,
                }
            else:
                results[name] = {"price": 0.0, "pct": 0.0, "tv": tv_sym}
        except Exception:
            results[name] = {"price": 0.0, "pct": 0.0, "tv": tv_sym}
    return results


@st.cache_data(ttl=REFRESH_INTERVAL_SEC)
def get_watchlist_and_subcat_data(_cache_bust: int = 0):
    """Lädt Watchlist, berechnet Tages-Performance sowie Gap zum ATH pro Unterkategorie."""
    empty_perf = pd.DataFrame()
    empty_subcat = pd.DataFrame(
        columns=["unterkategorie", "avg_ath_gap", "count"]
    )
    try:
        sup_client = _get_supabase_client()
        response = sup_client.table("watchlist").select("*").execute()
        df = pd.DataFrame(response.data)
        if df.empty:
            return empty_perf, empty_subcat

        df.columns = [str(c).strip().lower() for c in df.columns]
        ticker_col = next(
            (c for c in ["ticker", "symbol", "aktie"] if c in df.columns),
            None,
        )
        if not ticker_col:
            return empty_perf, empty_subcat

        name_col = next(
            (
                c
                for c in ["company_name", "name", "unternehmen"]
                if c in df.columns
            ),
            ticker_col,
        )
        sector_col = next(
            (
                c
                for c in ["sector", "sektor", "strategy_kategorie"]
                if c in df.columns
            ),
            None,
        )
        subcat_col = next(
            (
                c
                for c in ["unterkategorie", "sub_kategorie", "sector", "sektor"]
                if c in df.columns
            ),
            None,
        )
        gettex_col = next(
            (c for c in ["gettex_ticker", "gettex"] if c in df.columns), None
        )

        df = df.dropna(subset=[ticker_col]).copy()
        df["ticker_clean"] = (
            df[ticker_col].astype(str).str.strip().str.upper()
        )
        df = df[df["ticker_clean"] != ""]
        tickers = df["ticker_clean"].unique().tolist()
        if not tickers:
            return empty_perf, empty_subcat

        daily_pct_map = {}
        last_price_map = {}
        high_1y_map = {}

        try:
            hist_1y = yf.download(
                tickers,
                period="1y",
                interval="1d",
                progress=False,
                auto_adjust=True,
            )
            if not hist_1y.empty and "Close" in hist_1y:
                close_df = hist_1y["Close"]
                if isinstance(close_df, pd.Series):
                    close_df = close_df.to_frame(name=tickers[0])
                for t in tickers:
                    if t not in close_df.columns:
                        continue
                    s = close_df[t].dropna()
                    if len(s) >= 2:
                        curr = float(s.iloc[-1])
                        prev = float(s.iloc[-2])
                        if prev > 0:
                            daily_pct_map[t] = ((curr - prev) / prev) * 100.0
                        last_price_map[t] = curr
                        high_1y_map[t] = float(s.max())
                    elif len(s) == 1:
                        curr = float(s.iloc[-1])
                        last_price_map[t] = curr
                        high_1y_map[t] = curr
        except Exception:
            pass

        performances = []
        subcat_rows = []

        for _, row in df.iterrows():
            t_str = row["ticker_clean"]
            subcat_val = (
                str(row[subcat_col]).strip()
                if (
                    subcat_col
                    and pd.notna(row[subcat_col])
                    and str(row[subcat_col]).strip()
                )
                else "Ohne Unterkategorie"
            )
            if subcat_val.lower() in {"#bezug!", "nan", "none", "—"}:
                subcat_val = "Ohne Unterkategorie"

            curr_price = last_price_map.get(t_str)
            if curr_price is None and "current_price" in df.columns:
                try:
                    p_val = float(row["current_price"])
                    if p_val > 0:
                        curr_price = p_val
                except Exception:
                    pass

            ath_val = None
            if "distance_from_ath" in df.columns and pd.notna(
                row["distance_from_ath"]
            ):
                try:
                    ath_val = float(row["distance_from_ath"])
                except Exception:
                    ath_val = None

            if ath_val is None and curr_price and high_1y_map.get(t_str, 0) > 0:
                ath_val = (
                    (curr_price - high_1y_map[t_str]) / high_1y_map[t_str]
                ) * 100.0

            if ath_val is not None:
                subcat_rows.append(
                    {"unterkategorie": subcat_val, "ath_gap": ath_val}
                )

            if t_str in daily_pct_map and curr_price is not None:
                gt_tick = (
                    str(row[gettex_col]).strip()
                    if (
                        gettex_col
                        and pd.notna(row[gettex_col])
                        and str(row[gettex_col]).strip()
                    )
                    else t_str
                )
                tv_sym = (
                    f"GETTEX:{gt_tick}" if ":" not in gt_tick else gt_tick
                )
                performances.append({
                    "Firma": (
                        row[name_col]
                        if (name_col and pd.notna(row[name_col]))
                        else t_str
                    ),
                    "Sektor": (
                        row[sector_col]
                        if (sector_col and pd.notna(row[sector_col]))
                        else "N/A"
                    ),
                    "Unterkategorie": subcat_val,
                    "Chart": tv_url(tv_sym),
                    "Aktuell": round(float(curr_price), 2),
                    "Tageschange (%)": round(
                        float(daily_pct_map[t_str]), 2
                    ),
                })

        df_perf = pd.DataFrame(performances)
        if subcat_rows:
            df_sc_raw = pd.DataFrame(subcat_rows)
            df_subcat = (
                df_sc_raw.groupby("unterkategorie", as_index=False)
                .agg(
                    avg_ath_gap=("ath_gap", "mean"),
                    count=("ath_gap", "count"),
                )
                .sort_values(by="avg_ath_gap", ascending=True)
            )
        else:
            df_subcat = empty_subcat

        return df_perf, df_subcat
    except Exception:
        return empty_perf, empty_subcat


def _run_refresh(force: bool = False):
    now = time.time()
    last_ts = st.session_state.get("last_data_refresh_ts", 0.0)
    if force or (now - last_ts >= REFRESH_INTERVAL_SEC):
        st.session_state["cache_bust"] = (
            st.session_state.get("cache_bust", 0) + 1
        )
        st.session_state["last_data_refresh_ts"] = time.time()


# --- HAUPTPROGRAMM ---
if check_password():
    if "cache_bust" not in st.session_state:
        st.session_state["cache_bust"] = 0
    if "last_data_refresh_ts" not in st.session_state:
        st.session_state["last_data_refresh_ts"] = 0.0

    _run_refresh(force=False)

    age_sec = max(
        0.0, time.time() - st.session_state.get("last_data_refresh_ts", 0.0)
    )
    is_fresh = age_sec < REFRESH_INTERVAL_SEC
    last_dt_str = datetime.fromtimestamp(
        st.session_state["last_data_refresh_ts"]
    ).strftime("%H:%M:%S")

    col_head1, col_head2, col_head3 = st.columns([2.4, 1.3, 0.8])
    with col_head1:
        st.markdown(
            "<div class='terminal-header'>VISIONDZ <span class='terminal-accent'>//</span> TERMINAL</div>",
            unsafe_allow_html=True,
        )
    with col_head2:
        ampel_cls = "ampel-green" if is_fresh else "ampel-yellow"
        ampel_txt = (
            f"● GRÜN · STAND {last_dt_str}"
            if is_fresh
            else f"● GELB · UPDATE {last_dt_str}"
        )
        st.markdown(
            f"<div style='text-align: right; margin-top: 2px;'><span class='ampel-badge {ampel_cls}'>{ampel_txt}</span></div>",
            unsafe_allow_html=True,
        )
    with col_head3:
        if st.button("REFRESH", use_container_width=True):
            _run_refresh(force=True)
            st.rerun()

    st.markdown(
        "<div style='height: 1px; background-color: #21262d; margin: 0.5rem 0 0.85rem 0;'></div>",
        unsafe_allow_html=True,
    )

    cache_bust = st.session_state["cache_bust"]

    # --- EARNINGS WARNER ---
    try:
        sup_client = _get_supabase_client()
        swing_res = sup_client.table("swing_depot").select("*").execute()
        swing_positions = swing_res.data if swing_res.data else []

        if swing_positions:
            upcoming_earnings = []
            for pos in swing_positions:
                t = pos.get("ticker") or pos.get("symbol")
                comp_name = pos.get("unternehmen") or pos.get("name") or t
                if not t:
                    continue
                try:
                    ticker_obj = yf.Ticker(t)
                    cal = ticker_obj.calendar
                    earnings_date = None
                    if isinstance(cal, dict) and "Earnings Date" in cal:
                        dates = cal["Earnings Date"]
                        if isinstance(dates, list) and len(dates) > 0:
                            earnings_date = pd.to_datetime(dates[0]).date()

                    if not earnings_date:
                        ed_df = ticker_obj.get_earnings_dates(limit=2)
                        if ed_df is not None and not ed_df.empty:
                            future_dates = ed_df.index[
                                ed_df.index >= pd.Timestamp.today()
                            ]
                            if len(future_dates) > 0:
                                earnings_date = future_dates[0].date()

                    if earnings_date:
                        days_until = (earnings_date - date.today()).days
                        if 0 <= days_until <= 2:
                            upcoming_earnings.append({
                                "Ticker": t,
                                "Unternehmen": comp_name,
                                "Earnings Datum": earnings_date,
                                "Tage bis Earnings": days_until,
                            })
                except Exception:
                    continue

            if upcoming_earnings:
                st.markdown(
                    '<div class="section-header">EARNINGS WARNER // SWING DEPOT</div>',
                    unsafe_allow_html=True,
                )
                for row in sorted(
                    upcoming_earnings, key=lambda x: x["Tage bis Earnings"]
                ):
                    if row["Tage bis Earnings"] == 0:
                        timing_text = "HEUTE"
                        badge_bg = "#f85149"
                        badge_fg = "#ffffff"
                    else:
                        timing_text = (
                            "MORGEN"
                            if row["Tage bis Earnings"] == 1
                            else "IN 2 TAGEN"
                        )
                        badge_bg = "#FFFF00"
                        badge_fg = "#090b0e"

                    st.markdown(
                        f"""<div style="border-left: 3px solid {badge_bg}; background-color: #0c0f14; border-top: 1px solid #21262d; border-right: 1px solid #21262d; border-bottom: 1px solid #21262d; display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px; padding: 8px 12px;">
                            <div>
                                <span style="font-weight: 600; color: #f0f6fc; font-size: 0.85rem;">{html_lib.escape(str(row['Unternehmen']))} ({html_lib.escape(str(row['Ticker']))})</span><br>
                                <span style="color: #8b949e; font-size: 0.7rem;">Quartalszahlen am <b>{row['Earnings Datum'].strftime('%d.%m.%Y')}</b></span>
                            </div>
                            <div style="background-color: {badge_bg}; color: {badge_fg}; padding: 2px 8px; font-weight: 700; font-size: 0.65rem; letter-spacing: 0.06em;">
                                {timing_text}
                            </div>
                        </div>""",
                        unsafe_allow_html=True,
                    )
    except Exception:
        pass

    df_perf, df_subcat = get_watchlist_and_subcat_data(cache_bust)

    # --- DREITEILIGES LAYOUT ---
    col_macro, col_subcat, col_indices = st.columns([1, 1.45, 1])

    with col_macro:
        with st.container(border=True):
            st.markdown(
                '<div class="box-title">MAKRO, ROHSTOFFE & CRYPTO</div>',
                unsafe_allow_html=True,
            )
            macro_data = get_macro_commodities(cache_bust)
            for name, val in macro_data.items():
                render_card(
                    title=name,
                    value=f"{val['price']:,.2f}",
                    pct=val["pct"],
                    unit=val["unit"],
                    ath_gap=val.get("ath_gap"),
                    tv_symbol=val.get("tv", ""),
                )

    with col_subcat:
        with st.container(border=True):
            st.markdown(
                '<div class="box-title">UNTERKATEGORIEN // GAP ZUM ATH (%)</div>',
                unsafe_allow_html=True,
            )
            render_subcat_ath_bars(df_subcat)

    with col_indices:
        with st.container(border=True):
            st.markdown(
                '<div class="box-title">GLOBALE MÄRKTE & INDIZES</div>',
                unsafe_allow_html=True,
            )
            index_data = get_index_performance(cache_bust)
            for name, val in index_data.items():
                render_card(
                    title=name,
                    value=f"{val['price']:,.2f}",
                    pct=val["pct"],
                    tv_symbol=val.get("tv", ""),
                )

    # --- TOP GEWINNER & VERLIERER ---
    st.markdown(
        '<div class="section-header">TOP PERFORMANCE WATCHLIST</div>',
        unsafe_allow_html=True,
    )

    if not df_perf.empty and "Tageschange (%)" in df_perf.columns:
        df_sorted = df_perf.sort_values(
            by="Tageschange (%)", ascending=False
        ).reset_index(drop=True)
        col_win, col_loss = st.columns(2)

        conf_win = {
            "Chart": st.column_config.LinkColumn(
                "TradingView", display_text="Öffnen"
            ),
            "Tageschange (%)": st.column_config.NumberColumn(
                "Tageschange (%)", format="%.2f%%"
            ),
            "Aktuell": st.column_config.NumberColumn(format="%.2f"),
        }
        conf_loss = {
            "Chart": st.column_config.LinkColumn(
                "TradingView", display_text="Öffnen"
            ),
            "Tageschange (%)": st.column_config.NumberColumn(
                "Tageschange (%)", format="%.2f%%"
            ),
            "Aktuell": st.column_config.NumberColumn(format="%.2f"),
        }

        with col_win:
            st.markdown(
                '<div class="winner-title">TOP GEWINNER</div>',
                unsafe_allow_html=True,
            )
            st.dataframe(
                df_sorted.head(10),
                column_config=conf_win,
                hide_index=True,
                use_container_width=True,
            )
        with col_loss:
            st.markdown(
                '<div class="loser-title">TOP VERLIERER</div>',
                unsafe_allow_html=True,
            )
            st.dataframe(
                df_sorted.tail(10)
                .sort_values(by="Tageschange (%)")
                .reset_index(drop=True),
                column_config=conf_loss,
                hide_index=True,
                use_container_width=True,
            )
    else:
        st.info("Keine Watchlist-Daten verfügbar.")