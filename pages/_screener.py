import json
import altair as alt
import numpy as np
import pandas as pd
import streamlit as st
from supabase import create_client
import yfinance as yf

# Irma (Sektor-Assistenz) importieren
from employees_test.irma import IrmaSectorAssistant

# Passwort-Schutz
if "password_correct" not in st.session_state or not st.session_state.password_correct:
    st.error("Bitte zuerst auf der Startseite anmelden!")
    st.stop()

st.title("📊 Ticker-Screener")

# --- SEITENBAR & CACHE CONTROL ---
with st.sidebar:
    st.markdown("### ⚙️ Steuerung")
    if st.button("🔄 Cache leeren & Aktualisieren", use_container_width=True):
        st.cache_data.clear()
        st.success("Cache erfolgreich geleert!")
        st.rerun()

# Verbindung zu Supabase
URL = st.secrets["SUPABASE_URL"]
KEY = st.secrets["SUPABASE_KEY"]
supabase = create_client(URL, KEY)

# Irma initialisieren
irma = IrmaSectorAssistant(supabase)


# Caching für Daten & Exchange-Informationen
@st.cache_data(ttl=3600)
def get_stock_meta(tickers):
    prices = {}
    exchanges = {}
    if not tickers:
        return prices, exchanges
    for ticker in tickers:
        try:
            t = yf.Ticker(ticker)
            hist = t.history(period="1d")
            if not hist.empty:
                prices[ticker] = float(hist["Close"].iloc[-1])

            info = t.info
            exchanges[ticker] = info.get("exchange", "N/A")
        except Exception:
            continue
    return prices, exchanges


@st.cache_data(ttl=3600)
def get_ema_stats_bulk(tickers):
    stats = {}
    if not tickers:
        return stats
    try:
        data = yf.download(tickers, period="1mo", interval="1d", progress=False)
        if "Close" in data:
            data = data["Close"]
        for ticker in tickers:
            try:
                series = (
                    data[ticker].dropna()
                    if isinstance(data, pd.DataFrame)
                    else data.dropna()
                )
                if len(series) >= 20:
                    ema20 = series.ewm(span=20, adjust=False).mean().iloc[-1]
                    stats[ticker] = float(
                        ((series.iloc[-1] - ema20) / ema20) * 100
                    )
            except Exception:
                stats[ticker] = None
    except Exception:
        pass
    return stats


def is_elite(sig):
    return "elite" in str(sig).lower()


def infer_country(ticker: str, gettex_ticker: str = "", row_country=None) -> str:
    """Ermittelt das Land aus der DB oder leitet es pragmatisch vom Ticker ab."""
    if row_country and pd.notna(row_country) and str(row_country).strip():
        return str(row_country).strip()

    candidates = [str(ticker).strip().upper(), str(gettex_ticker).strip().upper()]
    suffix_map = {
        ".DE": "Deutschland",
        ".F": "Deutschland",
        ".PA": "Frankreich",
        ".AS": "Niederlande",
        ".MI": "Italien",
        ".MC": "Spanien",
        ".SW": "Schweiz",
        ".L": "Großbritannien",
        ".TO": "Kanada",
        ".AX": "Australien",
        ".T": "Japan",
        ".HK": "Hongkong",
    }
    for cand in candidates:
        if not cand:
            continue
        for suffix, country_name in suffix_map.items():
            if cand.endswith(suffix):
                return country_name

    t = candidates[0]
    if t and ("." not in t or t.endswith(".B") or t.endswith(".A")):
        return "USA"
    return "Unbekannt"


def load_invest_watchlist_tickers() -> list:
    """Lädt Ticker aus invest_watchlist in Supabase mit Session-Fallback."""
    if "local_invest_watchlist" not in st.session_state:
        st.session_state.local_invest_watchlist = []
    try:
        res = supabase.table("invest_watchlist").select("ticker").execute()
        db_tickers = [
            str(r["ticker"]).strip().upper()
            for r in (res.data or [])
            if r.get("ticker")
        ]
        st.session_state.local_invest_watchlist = db_tickers
        return db_tickers
    except Exception:
        return list(st.session_state.local_invest_watchlist)


def add_invest_watchlist_ticker(ticker: str):
    t = str(ticker).strip().upper()
    if not t:
        return
    if t not in st.session_state.get("local_invest_watchlist", []):
        st.session_state.setdefault("local_invest_watchlist", []).append(t)
    try:
        supabase.table("invest_watchlist").upsert(
            {"ticker": t}, on_conflict="ticker"
        ).execute()
    except Exception:
        pass


def remove_invest_watchlist_ticker(ticker: str):
    t = str(ticker).strip().upper()
    st.session_state["local_invest_watchlist"] = [
        x
        for x in st.session_state.get("local_invest_watchlist", [])
        if x != t
    ]
    try:
        supabase.table("invest_watchlist").delete().eq("ticker", t).execute()
    except Exception:
        pass


def calc_subcat_quotas(df_sig_subset: pd.DataFrame, wl_subcat_counts: dict) -> pd.DataFrame:
    """Berechnet Signal-Quote (%) pro Unterkategorie relativ zur Watchlist."""
    if df_sig_subset.empty:
        return pd.DataFrame(
            columns=[
                "unterkategorie",
                "signal_quota_percent",
                "signal_tickers",
                "total_tickers",
            ]
        )

    valid = df_sig_subset.copy()
    valid["unterkategorie"] = valid["unterkategorie"].fillna("").astype(str).str.strip()
    valid = valid[(valid["unterkategorie"] != "") & (valid["unterkategorie"] != "—")]
    if valid.empty:
        return pd.DataFrame(
            columns=[
                "unterkategorie",
                "signal_quota_percent",
                "signal_tickers",
                "total_tickers",
            ]
        )

    rows = []
    for subcat, grp in valid.groupby("unterkategorie"):
        sig_tickers = sorted(
            {str(t).strip().upper() for t in grp["ticker"].dropna() if str(t).strip()}
        )
        sig_count = len(sig_tickers)
        total_count = int(wl_subcat_counts.get(subcat, 0))
        if total_count <= 0:
            total_count = sig_count
        quota = (sig_count / total_count) * 100.0 if total_count > 0 else 0.0
        rows.append({
            "unterkategorie": subcat,
            "signal_quota_percent": quota,
            "signal_tickers": ", ".join(sig_tickers),
            "total_tickers": total_count,
        })

    out = pd.DataFrame(rows)
    if out.empty:
        return out
    return out.sort_values(by="signal_quota_percent", ascending=False).head(10)


# --- DATEN LADEN & VORBEREITEN (Basis für Diagramm & Tabellen) ---
try:
    response = supabase.table("signals").select("*").execute()
    df = pd.DataFrame(response.data)

    fav_response = supabase.table("favorites").select("ticker").execute()
    fav_tickers = (
        [row["ticker"] for row in fav_response.data] if fav_response.data else []
    )

    wl_sub_res = supabase.table("watchlist").select("ticker, unterkategorie").execute()
    subcat_map = {}
    wl_subcat_counts = {}
    if wl_sub_res.data:
        for wrow in wl_sub_res.data:
            t_key = str(wrow.get("ticker") or "").strip().upper()
            u_val = str(wrow.get("unterkategorie") or "").strip()
            if t_key and u_val:
                subcat_map[t_key] = u_val
                wl_subcat_counts[u_val] = wl_subcat_counts.get(u_val, 0) + 1

    if not df.empty:
        df = df.drop_duplicates(
            subset=["ticker", "signal_type"], keep="last"
        ).reset_index(drop=True)

        if "meta_data" in df.columns:
            def parse_meta(x):
                if isinstance(x, dict):
                    return x
                if isinstance(x, str) and x.startswith("{"):
                    try:
                        fixed_str = (
                            x.replace("'", '"')
                            .replace("true", "true")
                            .replace("false", "false")
                        )
                        return json.loads(fixed_str)
                    except Exception:
                        return {}
                return {}

            df["meta_data"] = df["meta_data"].apply(parse_meta)
            meta_df = pd.json_normalize(df["meta_data"])
            df = pd.concat([df.drop(columns=["meta_data"]), meta_df], axis=1)

        for col in [
            "gettex_ticker",
            "entry_price",
            "sector",
            "company_name",
            "candle_time",
            "ticker",
            "signal_type",
        ]:
            if col not in df.columns:
                df[col] = ""

        df["ticker_clean"] = df["ticker"].astype(str).str.strip().str.upper()
        if "unterkategorie" not in df.columns:
            df["unterkategorie"] = ""
        df["unterkategorie"] = df.apply(
            lambda r: str(r.get("unterkategorie") or "").strip()
            or subcat_map.get(r["ticker_clean"], "—"),
            axis=1,
        )

        df["is_favorite"] = df["ticker"].isin(fav_tickers)
        df["Chart"] = df["gettex_ticker"].apply(
            lambda x: f"https://www.tradingview.com/chart/?symbol={x}" if x else ""
        )

        unique_tickers = [t for t in df["ticker"].unique().tolist() if t]
        prices, exchanges = get_stock_meta(unique_tickers)
        ema_stats = get_ema_stats_bulk(unique_tickers)

        df["current_price"] = df["ticker"].map(prices)
        df["exchange"] = df["ticker"].map(exchanges)
        df["entry_price_num"] = pd.to_numeric(df["entry_price"], errors="coerce")

        # Exakte Performance seit Candle Time (Entry Price)
        df["Performance (%)"] = (
            (df["current_price"] - df["entry_price_num"]) / df["entry_price_num"]
        ) * 100
        df["EMA20_Dist_%"] = df["ticker"].map(ema_stats)

        # --- UNTERKATEGORIE FILTER & MODUS-AUSWAHL ---
        col_filter1, col_filter2, _ = st.columns([2, 2, 2])
        with col_filter1:
            signal_choice = st.selectbox(
                "🎯 Filter für Unterkategorie-Analyse:",
                options=["ALL", "ELITE", "ELITE_EMA", "KAUF", "KAUF_EMA"],
                format_func=lambda x: {
                    "ALL": "Alle Signale",
                    "ELITE": "Elite Signale",
                    "ELITE_EMA": "Elite + Über EMA20",
                    "KAUF": "Kauf Signale",
                    "KAUF_EMA": "Kauf + Über EMA20",
                }[x],
            )

        with col_filter2:
            sector_view_mode = st.selectbox(
                "🧩 Unterkategorie-Ansicht:",
                options=[
                    "🎯 Chancen-Score (Seit Signal)",
                    "📊 Prozentuale Signal-Quote (Alt)",
                ],
            )

        # Passendes Subset für den gewählten Filter ziehen
        df_filtered = df.copy()
        if signal_choice == "ELITE":
            df_filtered = df_filtered[df_filtered["signal_type"].apply(is_elite)]
        elif signal_choice == "ELITE_EMA":
            df_filtered = df_filtered[
                df_filtered["signal_type"].apply(is_elite)
                & (df_filtered["EMA20_Dist_%"].notna())
                & (df_filtered["EMA20_Dist_%"] >= 0)
            ]
        elif signal_choice == "KAUF":
            df_filtered = df_filtered[~df_filtered["signal_type"].apply(is_elite)]
        elif signal_choice == "KAUF_EMA":
            df_filtered = df_filtered[
                (~df_filtered["signal_type"].apply(is_elite))
                & (df_filtered["EMA20_Dist_%"].notna())
                & (df_filtered["EMA20_Dist_%"] >= 0)
            ]

        # Basis-Quoten pro Unterkategorie berechnen
        subcat_base = calc_subcat_quotas(df_filtered, wl_subcat_counts)

        if "Chancen-Score" in sector_view_mode:
            st.markdown(
                f"### 🎯 Top 10 Unterkategorien nach Chancen-Score ({signal_choice})"
            )

            if not subcat_base.empty and not df_filtered.empty:
                valid_perf = df_filtered.dropna(
                    subset=["Performance (%)", "unterkategorie"]
                )
                valid_perf = valid_perf[
                    (valid_perf["unterkategorie"] != "")
                    & (valid_perf["unterkategorie"] != "—")
                ]

                perf_agg = (
                    valid_perf.groupby("unterkategorie")["Performance (%)"]
                    .mean()
                    .reset_index()
                    .rename(columns={"Performance (%)": "avg_perf_since_signal"})
                )

                df_valid = pd.merge(
                    subcat_base, perf_agg, on="unterkategorie", how="inner"
                )

                valid_subcats = set(df_valid["unterkategorie"])
                ignored_subcats = [
                    s for s in subcat_base["unterkategorie"] if s not in valid_subcats
                ]

                if ignored_subcats:
                    st.warning(
                        f"⚠️ Ignorierte Unterkategorien (keine validen Kurs-/Entry-Daten): **{', '.join(ignored_subcats)}**"
                    )

                def calc_score(row):
                    perf = row["avg_perf_since_signal"]
                    quota = row.get("signal_quota_percent", 0)

                    if perf > 15.0:
                        exhaustion_penalty = 0.2
                    elif perf > 8.0:
                        exhaustion_penalty = 0.5
                    else:
                        exhaustion_penalty = 1.0

                    score = quota * exhaustion_penalty
                    if -10.0 <= perf < 0:
                        score += abs(perf) * 1.2
                    return score

                df_valid["opportunity_score"] = df_valid.apply(calc_score, axis=1)
                df_chart = df_valid.sort_values(
                    by="opportunity_score", ascending=False
                ).head(10)

                if not df_chart.empty:
                    chart = (
                        alt.Chart(df_chart)
                        .mark_bar(color="#3b82f6")
                        .encode(
                            x=alt.X(
                                "opportunity_score:Q",
                                title="Chancen-Score (Quote × Frische)",
                                axis=alt.Axis(format=".1f"),
                            ),
                            y=alt.Y(
                                "unterkategorie:N",
                                sort="-x",
                                title="Unterkategorie",
                            ),
                            tooltip=[
                                "unterkategorie",
                                alt.Tooltip(
                                    "opportunity_score:Q",
                                    format=".1f",
                                    title="Score",
                                ),
                                alt.Tooltip(
                                    "avg_perf_since_signal:Q",
                                    format=".2f",
                                    title="Ø Perf seit Signal (%)",
                                ),
                                alt.Tooltip(
                                    "signal_quota_percent:Q",
                                    format=".1f",
                                    title="Signal-Quote (%)",
                                ),
                                alt.Tooltip(
                                    "signal_tickers:Q", title="Ticker mit Signal"
                                ),
                            ],
                        )
                        .properties(height=420)
                    )
                    st.altair_chart(chart, use_container_width=True)
                else:
                    st.info("Keine validen Unterkategorie-Daten für den Chancen-Score.")
            else:
                st.info("Keine Daten für diesen Filter vorhanden.")

        else:
            st.markdown(
                f"### 🏆 Top 10 Unterkategorien nach Signal-Quote ({signal_choice})"
            )
            if not subcat_base.empty:
                chart = (
                    alt.Chart(subcat_base)
                    .mark_bar(color="#10b981")
                    .encode(
                        x=alt.X(
                            "signal_quota_percent:Q",
                            title="Signal-Quote (%)",
                            axis=alt.Axis(format=".1f"),
                        ),
                        y=alt.Y(
                            "unterkategorie:N",
                            sort="-x",
                            title="Unterkategorie",
                            axis=alt.Axis(
                                values=subcat_base["unterkategorie"].tolist()
                            ),
                        ),
                        tooltip=[
                            "unterkategorie",
                            alt.Tooltip(
                                "signal_quota_percent:Q",
                                format=".1f",
                                title="Quote (%)",
                            ),
                            alt.Tooltip(
                                "signal_tickers:Q", title="Ticker mit Signal"
                            ),
                            alt.Tooltip(
                                "total_tickers:Q",
                                title="Gesamt Ticker in Unterkategorie",
                            ),
                        ],
                    )
                    .properties(height=420)
                )
                st.altair_chart(chart, use_container_width=True)
            else:
                st.info(
                    "Für diese Filterkombination konnten keine Unterkategorie-Daten berechnet werden."
                )

        st.markdown("---")

        # --- TABS FÜR DIE EINZELNEN KATEGORIEN ---
        (
            tab_favs,
            tab_ema20_elite,
            tab_ema20,
            tab_unter_elite,
            tab_unter_ema20,
            tab_gesamt,
            tab_dip,
            tab_invest_wl,
        ) = st.tabs([
            "⭐ Favoriten",
            "🟣 EMA20+ELITE",
            "🟢 EMA20",
            "🟡 unter EMA20+ELITE",
            "🔴 unter EMA20",
            "📁 Gesamtliste",
            "📉 Dip-Scanner",
            "💎 Invest Watchlist",
        ])

        def show_table(
            df_subset, category_type="default", is_total_view=False
        ):
            d = df_subset.copy()
            if d.empty:
                st.info("Keine Daten für diese Filtereinstellung vorhanden.")
                return

            d["Action"] = False

            def get_company_prefix(row):
                sig = str(row.get("signal_type", "")).strip().lower()
                dist = row.get("EMA20_Dist_%", None)

                is_above_ema = False if pd.isna(dist) else (dist >= 0)
                is_el = "elite" in sig

                if category_type == "favorites":
                    return f"⭐ {row.get('company_name', '')}"
                elif category_type == "ema20_elite":
                    return f"🟣 {row.get('company_name', '')}"
                elif category_type == "ema20":
                    return f"🟢 {row.get('company_name', '')}"
                elif category_type == "unter_elite":
                    return f"🟡 {row.get('company_name', '')}"
                elif category_type == "unter_ema20":
                    return f"🔴 {row.get('company_name', '')}"
                elif category_type == "gesamt":
                    if is_el:
                        return (
                            f"🟣 {row.get('company_name', '')}"
                            if is_above_ema
                            else f"🟡 {row.get('company_name', '')}"
                        )
                    else:
                        return (
                            f"🟢 {row.get('company_name', '')}"
                            if is_above_ema
                            else f"🔴 {row.get('company_name', '')}"
                        )
                else:
                    return f"{row.get('company_name', '')}"

            d["company_name_formatted"] = d.apply(get_company_prefix, axis=1)

            if is_total_view:
                d["⭐"] = d["is_favorite"].apply(lambda x: "⭐" if x else "")
                cols = [
                    "⭐",
                    "Action",
                    "company_name_formatted",
                    "Chart",
                    "Performance (%)",
                    "candle_time",
                    "sector",
                    "unterkategorie",
                    "signal_type",
                    "gettex_ticker",
                ]
            else:
                cols = [
                    "Action",
                    "company_name_formatted",
                    "Chart",
                    "Performance (%)",
                    "candle_time",
                    "sector",
                    "unterkategorie",
                    "signal_type",
                    "gettex_ticker",
                ]

            conf = {
                "⭐": st.column_config.TextColumn("⭐", width="small"),
                "company_name_formatted": st.column_config.TextColumn(
                    "Firma", disabled=True
                ),
                "Chart": st.column_config.LinkColumn(
                    "Link", display_text="📈 Öffnen"
                ),
                "Performance (%)": st.column_config.NumberColumn(
                    "Performance", format="%.2f%%"
                ),
                "candle_time": st.column_config.TextColumn("Candle Time"),
                "sector": st.column_config.TextColumn("Sektor", disabled=True),
                "unterkategorie": st.column_config.TextColumn(
                    "Unterkategorie", disabled=True
                ),
                "signal_type": st.column_config.TextColumn(
                    "Signal Type", disabled=True
                ),
                "gettex_ticker": st.column_config.TextColumn(
                    "Gettex Ticker", disabled=True
                ),
                "Action": st.column_config.CheckboxColumn(
                    "Entfernen" if category_type == "favorites" else "Favorit",
                    default=False,
                ),
            }

            existing_cols = [c for c in cols if c in d.columns]

            if (
                "Performance (%)" in d.columns
                and not d["Performance (%)"].dropna().empty
            ):
                avg_perf = d["Performance (%)"].mean()
                st.metric("Ø Performance der Liste", f"{avg_perf:.2f}%")

            edited = st.data_editor(
                d[existing_cols],
                column_config=conf,
                hide_index=True,
                use_container_width=True,
            )

            changed_rows = edited[edited["Action"] == True]
            if not changed_rows.empty:
                for idx in changed_rows.index:
                    t_symbol = d.loc[idx, "ticker"]

                    if category_type == "favorites":
                        supabase.table("favorites").delete().eq(
                            "ticker", t_symbol
                        ).execute()
                    else:
                        supabase.table("favorites").upsert(
                            {"ticker": t_symbol}, on_conflict="ticker"
                        ).execute()
                st.rerun()

        # Tab 1: Favoriten
        with tab_favs:
            show_table(df[df["is_favorite"] == True], category_type="favorites")

        # Tab 2: EMA20 + ELITE
        with tab_ema20_elite:
            show_table(
                df[
                    (df["EMA20_Dist_%"].notna())
                    & (df["EMA20_Dist_%"] >= 0)
                    & (df["signal_type"].apply(is_elite))
                ],
                category_type="ema20_elite",
            )

        # Tab 3: EMA20
        with tab_ema20:
            show_table(
                df[
                    (df["EMA20_Dist_%"].notna())
                    & (df["EMA20_Dist_%"] >= 0)
                    & (~df["signal_type"].apply(is_elite))
                ],
                category_type="ema20",
            )

        # Tab 4: unter EMA20 + ELITE
        with tab_unter_elite:
            show_table(
                df[
                    (df["EMA20_Dist_%"].isna() | (df["EMA20_Dist_%"] < 0))
                    & (df["signal_type"].apply(is_elite))
                ],
                category_type="unter_elite",
            )

        # Tab 5: unter EMA20
        with tab_unter_ema20:
            show_table(
                df[
                    (df["EMA20_Dist_%"].isna() | (df["EMA20_Dist_%"] < 0))
                    & (~df["signal_type"].apply(is_elite))
                ],
                category_type="unter_ema20",
            )

        # Tab 6: Gesamtliste
        with tab_gesamt:
            show_table(df, category_type="gesamt", is_total_view=True)

        # --- TAB: DIP-SCANNER ---
        with tab_dip:
            st.subheader(
                "📉 Dip-Scanner: Aktien mit $\\ge$ 20% Korrektur vom Allzeithoch"
            )
            st.markdown(
                "Solide Werte aus deiner Watchlist (ohne Risk-Werte), die sich in einer tieferen"
                " Konsolidierung befinden."
            )

            try:
                dip_response = (
                    supabase.table("watchlist")
                    .select("*")
                    .lte("distance_from_ath", -20.0)
                    .neq("strategy_kategorie", "risk")
                    .order("distance_from_ath", desc=False)
                    .execute()
                )

                dip_data = dip_response.data

                if dip_data:
                    df_dip = pd.DataFrame(dip_data)
                    if "unterkategorie" not in df_dip.columns:
                        df_dip["unterkategorie"] = "—"
                    else:
                        df_dip["unterkategorie"] = df_dip["unterkategorie"].fillna("—")

                    df_dip["Chart"] = df_dip.get(
                        "gettex_ticker", pd.Series(dtype=str)
                    ).apply(
                        lambda x: (
                            f"https://www.tradingview.com/chart/?symbol={x}" if x else ""
                        )
                    )
                    df_dip["country"] = df_dip.apply(
                        lambda r: infer_country(
                            r.get("ticker", ""),
                            r.get("gettex_ticker", ""),
                            r.get("country") or r.get("land"),
                        ),
                        axis=1,
                    )

                    dip_cols = [
                        "company_name",
                        "Chart",
                        "sector",
                        "unterkategorie",
                        "country",
                        "current_price",
                        "ath",
                        "distance_from_ath",
                        "gettex_ticker",
                    ]
                    existing_dip_cols = [c for c in dip_cols if c in df_dip.columns]

                    dip_conf = {
                        "company_name": st.column_config.TextColumn(
                            "Firma", disabled=True
                        ),
                        "Chart": st.column_config.LinkColumn(
                            "Link", display_text="📈 Öffnen"
                        ),
                        "sector": st.column_config.TextColumn("Sektor", disabled=True),
                        "unterkategorie": st.column_config.TextColumn(
                            "Unterkategorie", disabled=True
                        ),
                        "country": st.column_config.TextColumn("Land", disabled=True),
                        "current_price": st.column_config.NumberColumn(
                            "Aktueller Kurs", format="€%.2f"
                        ),
                        "ath": st.column_config.NumberColumn(
                            "Allzeithoch (ATH)", format="€%.2f"
                        ),
                        "distance_from_ath": st.column_config.NumberColumn(
                            "Abstand vom ATH", format="%.2f%%"
                        ),
                        "gettex_ticker": st.column_config.TextColumn(
                            "Gettex Ticker", disabled=True
                        ),
                    }

                    st.dataframe(
                        df_dip[existing_dip_cols],
                        column_config=dip_conf,
                        hide_index=True,
                        use_container_width=True,
                    )
                else:
                    st.info(
                        "Aktuell befinden sich keine Aktien aus der Watchlist im Bereich"
                        " von -20% oder tiefer vom Allzeithoch."
                    )
            except Exception as e:
                st.error(f"Fehler beim Laden der Dip-Daten: {e}")

        # --- TAB: INVEST WATCHLIST ---
        with tab_invest_wl:
            st.subheader("💎 Invest Watchlist – Fair Values & Einstiegs-Check")
            st.markdown(
                "Wähle gezielt Aktien aus deiner Watchlist aus, um Fair Values, Potenzial und"
                " Bewertung für deinen Einstieg zu vergleichen."
            )

            try:
                wl_full_res = supabase.table("watchlist").select("*").execute()
                fv_full_res = supabase.table("fair_value_cache").select("*").execute()

                df_wl_all = (
                    pd.DataFrame(wl_full_res.data)
                    if wl_full_res.data
                    else pd.DataFrame()
                )
                df_fv_all = (
                    pd.DataFrame(fv_full_res.data)
                    if fv_full_res.data
                    else pd.DataFrame()
                )

                if not df_wl_all.empty:
                    df_wl_all.columns = [str(c).lower() for c in df_wl_all.columns]
                    df_wl_all["ticker"] = (
                        df_wl_all["ticker"].astype(str).str.strip().str.upper()
                    )
                    if "company_name" not in df_wl_all.columns:
                        df_wl_all["company_name"] = df_wl_all.get(
                            "name", df_wl_all["ticker"]
                        )
                    else:
                        df_wl_all["company_name"] = df_wl_all["company_name"].fillna(
                            df_wl_all.get("name", df_wl_all["ticker"])
                        )

                    option_map = {}
                    for _, wrow in df_wl_all.sort_values("company_name").iterrows():
                        t_sym = wrow["ticker"]
                        c_name = wrow.get("company_name") or t_sym
                        option_map[f"{c_name} ({t_sym})"] = t_sym

                    with st.form("add_invest_wl_form"):
                        col_add1, col_add2 = st.columns([3, 1])
                        with col_add1:
                            picked_label = st.selectbox(
                                "Aktie aus Watchlist hinzufügen:",
                                options=list(option_map.keys()),
                            )
                        with col_add2:
                            st.markdown("<br>", unsafe_allow_html=True)
                            submitted_add = st.form_submit_button(
                                "➕ Hinzufügen", use_container_width=True
                            )

                        if submitted_add and picked_label:
                            add_invest_watchlist_ticker(option_map[picked_label])
                            st.success(f"{picked_label} zur Invest Watchlist hinzugefügt.")
                            st.rerun()

                selected_invest_tickers = load_invest_watchlist_tickers()

                if not selected_invest_tickers:
                    st.info(
                        "Deine Invest Watchlist ist noch leer. Füge oben Aktien aus der"
                        " Watchlist hinzu."
                    )
                else:
                    df_inv_view = df_wl_all[
                        df_wl_all["ticker"].isin(selected_invest_tickers)
                    ].copy()

                    if not df_fv_all.empty:
                        df_fv_all.columns = [str(c).lower() for c in df_fv_all.columns]
                        df_fv_all["ticker"] = (
                            df_fv_all["ticker"].astype(str).str.strip().str.upper()
                        )
                        df_inv_view = pd.merge(
                            df_inv_view,
                            df_fv_all,
                            on="ticker",
                            how="left",
                            suffixes=("_wl", "_fv"),
                        )

                    if "company_name_wl" in df_inv_view.columns:
                        df_inv_view["unternehmen"] = df_inv_view["company_name_wl"]
                    elif "company_name" in df_inv_view.columns:
                        df_inv_view["unternehmen"] = df_inv_view["company_name"]
                    else:
                        df_inv_view["unternehmen"] = df_inv_view["ticker"]

                    sec_col_inv = next(
                        (
                            c
                            for c in ["sector_wl", "sector", "sektor_fv", "sektor"]
                            if c in df_inv_view.columns
                        ),
                        None,
                    )
                    df_inv_view["sektor"] = (
                        df_inv_view[sec_col_inv].fillna("Standard")
                        if sec_col_inv
                        else "Standard"
                    )

                    subcat_col_inv = next(
                        (
                            c
                            for c in [
                                "unterkategorie_wl",
                                "unterkategorie_fv",
                                "unterkategorie",
                            ]
                            if c in df_inv_view.columns
                        ),
                        None,
                    )
                    df_inv_view["unterkategorie"] = (
                        df_inv_view[subcat_col_inv].fillna("—")
                        if subcat_col_inv
                        else "—"
                    )

                    price_col_inv = next(
                        (
                            c
                            for c in ["aktueller_preis", "current_price"]
                            if c in df_inv_view.columns
                        ),
                        None,
                    )
                    df_inv_view["kurs_eur"] = (
                        pd.to_numeric(df_inv_view[price_col_inv], errors="coerce")
                        if price_col_inv
                        else np.nan
                    )

                    fv_col_inv = pd.to_numeric(
                        df_inv_view.get("fair_value"), errors="coerce"
                    )
                    inv_fv_col = pd.to_numeric(
                        df_inv_view.get("investing_fair_value"), errors="coerce"
                    )
                    df_inv_view["fair_value_eur"] = fv_col_inv
                    df_inv_view["investing_fv_eur"] = inv_fv_col

                    kombi_fv_series = np.where(
                        fv_col_inv.notna() & inv_fv_col.notna(),
                        (2.0 * fv_col_inv + 1.0 * inv_fv_col) / 3.0,
                        fv_col_inv,
                    )
                    df_inv_view["kombi_fv_eur"] = kombi_fv_series

                    df_inv_view["potenzial_pct"] = np.where(
                        df_inv_view["kurs_eur"].notna()
                        & (df_inv_view["kurs_eur"] > 0)
                        & df_inv_view["fair_value_eur"].notna(),
                        (
                            (
                                df_inv_view["fair_value_eur"]
                                - df_inv_view["kurs_eur"]
                            )
                            / df_inv_view["kurs_eur"]
                        )
                        * 100.0,
                        np.nan,
                    )
                    df_inv_view["kombi_potenzial_pct"] = np.where(
                        df_inv_view["kurs_eur"].notna()
                        & (df_inv_view["kurs_eur"] > 0)
                        & df_inv_view["kombi_fv_eur"].notna(),
                        (
                            (
                                df_inv_view["kombi_fv_eur"]
                                - df_inv_view["kurs_eur"]
                            )
                            / df_inv_view["kurs_eur"]
                        )
                        * 100.0,
                        np.nan,
                    )

                    inv_cols = [
                        "unternehmen",
                        "ticker",
                        "sektor",
                        "unterkategorie",
                        "kurs_eur",
                        "fair_value_eur",
                        "investing_fv_eur",
                        "kombi_fv_eur",
                        "potenzial_pct",
                        "kombi_potenzial_pct",
                    ]
                    existing_inv_cols = [
                        c for c in inv_cols if c in df_inv_view.columns
                    ]

                    st.dataframe(
                        df_inv_view[existing_inv_cols],
                        hide_index=True,
                        use_container_width=True,
                        column_config={
                            "unternehmen": st.column_config.TextColumn(
                                "Unternehmen"
                            ),
                            "ticker": st.column_config.TextColumn("Ticker"),
                            "sektor": st.column_config.TextColumn("Sektor"),
                            "unterkategorie": st.column_config.TextColumn(
                                "Unterkategorie"
                            ),
                            "kurs_eur": st.column_config.NumberColumn(
                                "Kurs", format="%.2f"
                            ),
                            "fair_value_eur": st.column_config.NumberColumn(
                                "Buffett FV", format="%.2f"
                            ),
                            "investing_fv_eur": st.column_config.NumberColumn(
                                "Investing FV", format="%.2f"
                            ),
                            "kombi_fv_eur": st.column_config.NumberColumn(
                                "Kombi FV", format="%.2f"
                            ),
                            "potenzial_pct": st.column_config.NumberColumn(
                                "FV-Potenzial", format="%.1f%%"
                            ),
                            "kombi_potenzial_pct": st.column_config.NumberColumn(
                                "Kombi-Potenzial", format="%.1f%%"
                            ),
                        },
                    )

                    to_remove = st.selectbox(
                        "Aktie aus Invest Watchlist entfernen:",
                        options=[""] + selected_invest_tickers,
                    )
                    if to_remove and st.button("🗑️ Entfernen"):
                        remove_invest_watchlist_ticker(to_remove)
                        st.rerun()

            except Exception as e:
                st.error(f"Fehler beim Laden der Invest Watchlist: {e}")

except Exception as e:
    st.error(f"Fehler beim Laden der Daten: {e}")