import numpy as np
import pandas as pd
import streamlit as st
from supabase import create_client

st.set_page_config(
    layout="wide",
    page_title="VisionDZ - Fair Value Screener",
    page_icon="📐",
)

if not st.session_state.get("password_correct", False):
    st.warning("Bitte melde dich zuerst auf der Hauptseite an.")
    st.stop()

try:
    URL = st.secrets["SUPABASE_URL"]
    KEY = st.secrets["SUPABASE_KEY"]
    supabase = create_client(URL, KEY)
except Exception as e:
    st.error(f"Fehler beim Verbinden mit Supabase: {e}")
    st.stop()

st.title("📐 Autonomer Fair Value Screener")
st.markdown(
    "Tagesaktuelle Bewertung des inneren Wertes (Buffett vs. Investing Multi-Modell, 2:1 gewichtet)."
)

st.divider()


def infer_country(ticker: str, gettex_ticker: str = "", row_country=None) -> str:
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


try:
    with st.spinner("Lade aufbereitete Daten..."):
        res_watchlist = supabase.table("watchlist").select("*").execute()
        res_cache = supabase.table("fair_value_cache").select("*").execute()

        df_watchlist = (
            pd.DataFrame(res_watchlist.data) if res_watchlist.data else pd.DataFrame()
        )
        df_cache = (
            pd.DataFrame(res_cache.data) if res_cache.data else pd.DataFrame()
        )

        if df_watchlist.empty:
            st.warning("⚠️ Die Watchlist ist leer.")
            st.stop()

        df_watchlist = df_watchlist.rename(columns=lambda x: str(x).strip().lower())
        df_watchlist["ticker"] = (
            df_watchlist["ticker"].astype(str).str.strip().str.upper()
        )

        if not df_cache.empty:
            df_cache = df_cache.rename(columns=lambda x: str(x).strip().lower())
            df_cache["ticker"] = (
                df_cache["ticker"].astype(str).str.strip().str.upper()
            )
            df = pd.merge(
                df_watchlist,
                df_cache,
                on="ticker",
                how="left",
                suffixes=("_watchlist", "_cache"),
            )
        else:
            df = df_watchlist
            st.info(
                "ℹ️ Fritz hat noch keine Cache-Daten hinterlegt. Führe einmal"
                " `python -m employees_test.fritz` aus."
            )

except Exception as e:
    st.error(f"Fehler beim Laden der Daten: {e}")
    df = pd.DataFrame()

if not df.empty:
    if "company_name" in df.columns:
        df["unternehmen"] = df["company_name"].fillna(df.get("name", df["ticker"]))
    elif "name" in df.columns:
        df["unternehmen"] = df["name"].fillna(df["ticker"])
    else:
        df["unternehmen"] = df["ticker"]

    sector_col = next(
        (c for c in ["sector_watchlist", "sector", "sektor"] if c in df.columns),
        None,
    )
    df["sektor"] = df[sector_col].fillna("Standard") if sector_col else "Standard"

    subcat_col = next(
        (
            c
            for c in [
                "unterkategorie_watchlist",
                "unterkategorie_cache",
                "unterkategorie",
                "sub_kategorie",
            ]
            if c in df.columns
        ),
        None,
    )
    df["unterkategorie"] = (
        df[subcat_col].fillna("—") if subcat_col else "—"
    )

    raw_gettex_col = next(
        (
            c
            for c in ["gettex_ticker_watchlist", "gettex_ticker", "gettex_ticker_cache"]
            if c in df.columns
        ),
        None,
    )
    df["gettex_ticker"] = (
        df[raw_gettex_col].fillna("").astype(str).str.strip()
        if raw_gettex_col
        else ""
    )

    raw_country_col = next(
        (
            c
            for c in ["country_watchlist", "country", "land_watchlist", "land"]
            if c in df.columns
        ),
        None,
    )
    df["land"] = df.apply(
        lambda r: infer_country(
            r.get("ticker", ""),
            r.get("gettex_ticker", ""),
            r.get(raw_country_col) if raw_country_col else None,
        ),
        axis=1,
    )

    fv_col = next(
        (
            c
            for c in ["fair_value_cache", "fair_value", "fair_value_watchlist"]
            if c in df.columns
        ),
        None,
    )
    inv_col = next(
        (
            c
            for c in [
                "investing_fair_value_cache",
                "investing_fair_value",
                "investing_fair_value_watchlist",
                "iv_fv",
                "iv_fv_cache",
            ]
            if c in df.columns
        ),
        None,
    )
    price_col = next(
        (
            c
            for c in ["aktueller_preis_cache", "aktueller_preis", "current_price"]
            if c in df.columns
        ),
        None,
    )

    fv_num = (
        pd.to_numeric(df[fv_col], errors="coerce")
        if fv_col
        else pd.Series(np.nan, index=df.index)
    )
    inv_num = (
        pd.to_numeric(df[inv_col], errors="coerce")
        if inv_col
        else pd.Series(np.nan, index=df.index)
    )
    price_num = (
        pd.to_numeric(df[price_col], errors="coerce")
        if price_col
        else pd.Series(np.nan, index=df.index)
    )

    df["aktueller_preis"] = price_num
    df["fair_value"] = fv_num
    df["investing_fair_value"] = inv_num

    kombi_fv = np.where(
        fv_num.notna() & inv_num.notna(),
        (2.0 * fv_num + 1.0 * inv_num) / 3.0,
        fv_num,
    )
    df["kombi_potential_pct"] = np.where(
        price_num.notna() & (price_num > 0) & pd.notna(kombi_fv),
        ((kombi_fv - price_num) / price_num) * 100.0,
        np.nan,
    )

    def make_tv_link(row):
        t = str(row.get("gettex_ticker") or row.get("ticker") or "").strip()
        if not t:
            return ""
        t_symbol = f"GETTEX:{t}" if ":" not in t else t
        return f"https://www.tradingview.com/chart/?symbol={t_symbol}"

    df["chart"] = df.apply(make_tv_link, axis=1)

    df_filtered = df.copy()

    status_col = "status" if "status" in df_filtered.columns else None
    if status_col:
        statuses = df_filtered[status_col].dropna().unique().tolist()
        if statuses:
            selected_status = st.multiselect(
                "Nach Status filtern:",
                options=statuses,
                default=statuses,
            )
            df_filtered = df_filtered[df_filtered[status_col].isin(selected_status)]

    subcats = sorted(df_filtered["unterkategorie"].dropna().unique().tolist())
    if subcats:
        selected_subcats = st.multiselect(
            "Nach Unterkategorie filtern:",
            options=subcats,
            default=subcats,
        )
        df_filtered = df_filtered[
            df_filtered["unterkategorie"].isin(selected_subcats)
        ]

    target_cols = [
        "unternehmen",
        "sektor",
        "unterkategorie",
        "land",
        "aktueller_preis",
        "fair_value",
        "investing_fair_value",
        "potential_pct",
        "kombi_potential_pct",
        "status",
        "distance_from_ath",
        "chart",
        "ticker",
        "gettex_ticker",
    ]
    for col in target_cols:
        if col not in df_filtered.columns:
            df_filtered[col] = np.nan

    df_display = df_filtered[target_cols].copy()

    st.markdown("### 📊 Bewertungsübersicht")

    st.dataframe(
        df_display,
        use_container_width=True,
        hide_index=True,
        column_config={
            "unternehmen": st.column_config.TextColumn("Unternehmen", width="medium"),
            "sektor": st.column_config.TextColumn("Sektor"),
            "unterkategorie": st.column_config.TextColumn("Unterkategorie"),
            "land": st.column_config.TextColumn("Land"),
            "aktueller_preis": st.column_config.NumberColumn(
                "Aktueller Kurs", format="%.2f"
            ),
            "fair_value": st.column_config.NumberColumn(
                "Fair Value", format="%.2f"
            ),
            "investing_fair_value": st.column_config.NumberColumn(
                "Investing FV", format="%.2f"
            ),
            "potential_pct": st.column_config.NumberColumn(
                "Potenzial", format="%.1f %%"
            ),
            "kombi_potential_pct": st.column_config.NumberColumn(
                "Kombi-Potenzial", format="%.1f %%"
            ),
            "status": st.column_config.TextColumn("Bewertung"),
            "distance_from_ath": st.column_config.NumberColumn(
                "Abstand ATH", format="%.1f %%"
            ),
            "chart": st.column_config.LinkColumn("Chart", display_text="📈 Öffnen"),
            "ticker": st.column_config.TextColumn("Ticker"),
            "gettex_ticker": st.column_config.TextColumn("Gettex Ticker"),
        },
    )
else:
    st.warning("Keine Daten zur Anzeige verfügbar.")