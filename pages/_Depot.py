from datetime import datetime
from supabase import create_client
import pandas as pd
import streamlit as st
import yfinance as yf
import plotly.express as px

st.set_page_config(
    layout="wide",
    page_title="VisionDZ - Depot & Journal",
    page_icon="📈",
)

if not st.session_state.get("password_correct", False):
    st.warning("Bitte melde dich zuerst auf der Hauptseite an.")
    st.stop()

URL = st.secrets["SUPABASE_URL"]
KEY = st.secrets["SUPABASE_KEY"]
supabase = create_client(URL, KEY)

st.title("📈 VisionDZ - Depot & Trading Journal")
st.markdown(
    "Live-Überwachung der Portfolios und lückenloses Journal geschlossener Trades nach Dalio-Prinzipien."
)

tab_depot, tab_journal, tab_new_trade = st.tabs([
    "💼 Offene Depots",
    "📖 Trade Journal (Geschlossen)",
    "➕ Position öffnen / schließen",
])

depot_tables = {
    "Invest Depot": "invest_depot",
    "Swing Depot": "swing_depot",
    "Risiko Depot": "risk_depot",
}


def infer_country(ticker: str, row_country=None, wl_country=None) -> str:
    """Ermittelt das Land aus DB/Watchlist oder leitet es pragmatisch vom Ticker ab."""
    for c in (row_country, wl_country):
        if c and pd.notna(c) and str(c).strip():
            return str(c).strip()

    t = str(ticker).strip().upper()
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
    for suffix, country_name in suffix_map.items():
        if t.endswith(suffix):
            return country_name

    # US-Ticker haben typischerweise keinen Börsensuffix (oder nur Klassen-Punkt wie BRK.B / BF.A)
    if "." not in t or t.endswith(".B") or t.endswith(".A"):
        return "USA"
    return "Unbekannt"


# ==========================================
# TAB 1: DIE AKTIVEN DEPOTS (MIT FAIR VALUE, UNTERKATEGORIE- & LÄNDER-DIAGRAMM)
# ==========================================
with tab_depot:
    st.subheader("Aktive, offene Positionen & Live-Marktwerte")

    selected_depot_ui = st.radio(
        "Wähle das Depot:",
        list(depot_tables.keys()),
        horizontal=True,
        key="depot_radio",
    )

    target_table = depot_tables[selected_depot_ui]

    try:
        # Watchlist laden (für Namen, Sektoren, Unterkategorien und optional Land)
        ticker_to_name = {}
        ticker_to_sector = {}
        ticker_to_subcat = {}
        ticker_to_country = {}
        try:
            wl_res = supabase.table("watchlist").select("*").execute()
            watchlist_data = wl_res.data if wl_res.data else []
            for item in watchlist_data:
                t_key = item.get("ticker")
                if not t_key:
                    continue
                t_norm = str(t_key).strip().upper()
                ticker_to_name[t_norm] = (
                    item.get("company_name") or item.get("name") or t_norm
                )
                s = (
                    item.get("sector")
                    or item.get("sektor")
                    or item.get("strategy_kategorie")
                    or "Unbekannt"
                )
                ticker_to_sector[t_norm] = s
                u = item.get("unterkategorie") or item.get("sub_kategorie")
                if u and pd.notna(u) and str(u).strip():
                    ticker_to_subcat[t_norm] = str(u).strip()
                c = item.get("country") or item.get("land")
                if c and pd.notna(c):
                    ticker_to_country[t_norm] = str(c).strip()
        except Exception:
            pass

        # Fair Value Cache laden
        try:
            fv_res = (
                supabase.table("fair_value_cache")
                .select("ticker, fair_value, potential_pct, status")
                .execute()
            )
            df_fv = pd.DataFrame(fv_res.data) if fv_res.data else pd.DataFrame()
            if not df_fv.empty:
                df_fv.columns = [str(c).lower() for c in df_fv.columns]
        except Exception:
            df_fv = pd.DataFrame()

        response = supabase.table(target_table).select("*").execute()
        positions = response.data

        if positions:
            df_pos = pd.DataFrame(positions)

            tickers = df_pos["ticker"].dropna().unique().tolist()
            live_prices = {}
            if tickers:
                try:
                    df_hist = yf.download(
                        tickers, period="2d", progress=False, auto_adjust=True
                    )
                    for t in tickers:
                        try:
                            if len(tickers) == 1:
                                series = df_hist["Close"].dropna()
                            else:
                                series = df_hist["Close"][t].dropna()
                            val = (
                                float(series.iloc[-1])
                                if not series.empty
                                else None
                            )
                            if val is not None and pd.notna(val) and val > 0:
                                live_prices[t] = val
                        except Exception:
                            pass
                except Exception:
                    pass

            portfolio_data = []
            total_value = 0.0
            total_invested = 0.0
            fallback_tickers = []

            for _, row in df_pos.iterrows():
                ticker = row["ticker"]
                t_norm = str(ticker).strip().upper()
                db_unternehmen = row.get("unternehmen", None)
                if not db_unternehmen or pd.isna(db_unternehmen):
                    company_name = ticker_to_name.get(t_norm, ticker)
                else:
                    company_name = db_unternehmen

                sector = (
                    row.get("sector")
                    or row.get("sektor")
                    or ticker_to_sector.get(t_norm, "Unbekannt")
                )
                raw_subcat = (
                    row.get("unterkategorie")
                    or row.get("sub_kategorie")
                    or ticker_to_subcat.get(t_norm)
                )
                subcat = (
                    str(raw_subcat).strip()
                    if raw_subcat and pd.notna(raw_subcat) and str(raw_subcat).strip()
                    else (sector if sector and sector != "Unbekannt" else "Unbekannt")
                )
                country = infer_country(
                    ticker,
                    row_country=row.get("country") or row.get("land"),
                    wl_country=ticker_to_country.get(t_norm),
                )

                shares = float(row["anzahl"])
                buy_price = float(row["buy_price"])

                if ticker in live_prices:
                    curr_price = live_prices[ticker]
                    kurs_quelle = "🟢 Live"
                else:
                    curr_price = buy_price
                    kurs_quelle = "⚠️ Einstiegskurs"
                    fallback_tickers.append(f"{company_name} ({ticker})")

                inv_val = shares * buy_price
                curr_val = shares * curr_price
                pnl_pct = (
                    ((curr_price - buy_price) / buy_price) * 100
                    if buy_price > 0
                    else 0.0
                )

                total_invested += inv_val
                total_value += curr_val

                try:
                    supabase.table(target_table).update({
                        "live_kurs": curr_price,
                        "gesamtwert": curr_val,
                        "performance": pnl_pct,
                    }).eq("id", row["id"]).execute()
                except Exception:
                    pass

                portfolio_data.append({
                    "ID": row["id"],
                    "Unternehmen": company_name,
                    "Ticker": ticker,
                    "Sektor": sector,
                    "Unterkategorie": subcat,
                    "Land": country,
                    "Datum Einstieg": row.get("datum_einstieg", "N/A"),
                    "Anzahl": shares,
                    "Kaufpreis (€)": buy_price,
                    "Live-Kurs (€)": curr_price,
                    "Kursbasis": kurs_quelle,
                    "Gesamtwert (€)": curr_val,
                    "Performance (%)": pnl_pct,
                })

            total_pnl = total_value - total_invested
            total_pnl_pct = (
                (total_pnl / total_invested) * 100
                if total_invested > 0
                else 0.0
            )

            if fallback_tickers:
                st.info(
                    "Für folgende Positionen lagen aktuell keine Live-Kurse vor – "
                    "für Berechnung und Diagramme wurde der Einstiegskurs verwendet: "
                    + ", ".join(sorted(set(fallback_tickers)))
                )

            m1, m2, m3 = st.columns(3)
            m1.metric("Gesamtwert Depot", f"{total_value:,.2f} €")
            m2.metric("Gesamtes Invest", f"{total_invested:,.2f} €")
            m3.metric(
                "Gesamt-Performance",
                f"{total_pnl:+.2f} €",
                f"{total_pnl_pct:+.2f}%",
            )

            st.divider()

            df_display = pd.DataFrame(portfolio_data)

            # Unterkategorien- & Länderverteilung als zwei Donut-Charts nebeneinander
            if not df_display.empty and "Gesamtwert (€)" in df_display.columns:
                col_sec, col_cnt = st.columns(2)

                with col_sec:
                    st.markdown(
                        "#### 🥧 Unterkategorienverteilung (nach Gesamtwert)"
                    )
                    subcat_df = (
                        df_display.groupby("Unterkategorie", as_index=False)[
                            "Gesamtwert (€)"
                        ]
                        .sum()
                        .sort_values("Gesamtwert (€)", ascending=False)
                    )
                    fig_sec = px.pie(
                        subcat_df,
                        names="Unterkategorie",
                        values="Gesamtwert (€)",
                        hole=0.4,
                        color_discrete_sequence=px.colors.qualitative.Prism,
                    )
                    fig_sec.update_traces(
                        textposition="inside", textinfo="percent+label"
                    )
                    fig_sec.update_layout(
                        margin=dict(t=10, b=10, l=10, r=10), height=310
                    )
                    st.plotly_chart(fig_sec, use_container_width=True)

                with col_cnt:
                    st.markdown("#### 🌍 Länderverteilung (nach Gesamtwert)")
                    country_df = (
                        df_display.groupby("Land", as_index=False)[
                            "Gesamtwert (€)"
                        ]
                        .sum()
                        .sort_values("Gesamtwert (€)", ascending=False)
                    )
                    fig_cnt = px.pie(
                        country_df,
                        names="Land",
                        values="Gesamtwert (€)",
                        hole=0.4,
                        color_discrete_sequence=px.colors.qualitative.Set2,
                    )
                    fig_cnt.update_traces(
                        textposition="inside", textinfo="percent+label"
                    )
                    fig_cnt.update_layout(
                        margin=dict(t=10, b=10, l=10, r=10), height=310
                    )
                    st.plotly_chart(fig_cnt, use_container_width=True)

            st.divider()

            # Fair Value Daten über den Ticker mergen
            if not df_fv.empty and "Ticker" in df_display.columns:
                df_display = pd.merge(
                    df_display,
                    df_fv.rename(columns={"ticker": "Ticker"}),
                    on="Ticker",
                    how="left",
                )

            st.dataframe(
                df_display.drop(columns=["ID"], errors="ignore"),
                column_config={
                    "Kaufpreis (€)": st.column_config.NumberColumn(
                        format="%.2f €"
                    ),
                    "Live-Kurs (€)": st.column_config.NumberColumn(
                        format="%.2f €"
                    ),
                    "Kursbasis": st.column_config.TextColumn("Kursbasis"),
                    "Gesamtwert (€)": st.column_config.NumberColumn(
                        format="%.2f €"
                    ),
                    "Performance (%)": st.column_config.NumberColumn(
                        format="%.2f%%"
                    ),
                    "Anzahl": st.column_config.NumberColumn(format="%.4f"),
                    "fair_value": st.column_config.NumberColumn(
                        "Fair Value", format="%.2f €"
                    ),
                    "potential_pct": st.column_config.NumberColumn(
                        "Potenzial", format="%.1f %%"
                    ),
                    "status": st.column_config.TextColumn("Bewertung"),
                },
                use_container_width=True,
            )

        else:
            st.info(
                f"Keine offenen Positionen im `{selected_depot_ui}` vorhanden."
            )

    except Exception as e:
        st.error(f"Fehler beim Laden von `{target_table}`: {e}")

# ==========================================
# TAB 2: DAS TRADING JOURNAL (GESCHLOSSENE TRADES)
# ==========================================
with tab_journal:
    try:
        res_journal = (
            supabase.table("trade_journal")
            .select("*")
            .order("ausstieg_datum_zeit", desc=True)
            .execute()
        )
        journal_data = res_journal.data

        if journal_data:
            df_j = pd.DataFrame(journal_data)

            try:
                wl_res = (
                    supabase.table("watchlist")
                    .select("ticker, company_name")
                    .execute()
                )
                j_ticker_to_name = (
                    {
                        item["ticker"]: item.get("company_name", item["ticker"])
                        for item in wl_res.data
                    }
                    if wl_res.data
                    else {}
                )
            except Exception:
                j_ticker_to_name = {}

            def resolve_journal_name(row):
                val = row.get("unternehmen", None)
                if val and pd.notna(val):
                    return val
                t = row["ticker"]
                return j_ticker_to_name.get(t, t)

            df_j["Unternehmen"] = df_j.apply(resolve_journal_name, axis=1)

            filter_options = ["Alle Mandate"] + list(depot_tables.keys())
            selected_journal_filter = st.selectbox(
                "Journal filtern nach Mandat:", filter_options
            )

            if selected_journal_filter != "Alle Mandate":
                df_j_filtered = df_j[
                    df_j["signaltype"] == selected_journal_filter
                ]
            else:
                df_j_filtered = df_j

            total_trades = len(df_j_filtered)

            if (
                "g_v" in df_j_filtered.columns
                and df_j_filtered["g_v"].notna().any()
            ):
                winning_trades = len(df_j_filtered[df_j_filtered["g_v"] > 0])
                losing_trades = len(df_j_filtered[df_j_filtered["g_v"] < 0])
                win_rate = (
                    (winning_trades / total_trades) * 100
                    if total_trades > 0
                    else 0
                )
                total_g_v = df_j_filtered["g_v"].sum()
                avg_g_v = df_j_filtered["g_v"].mean()
            else:
                winning_trades, losing_trades, win_rate, total_g_v, avg_g_v = (
                    0,
                    0,
                    0,
                    0,
                    0,
                )

            if (
                "performance" in df_j_filtered.columns
                and df_j_filtered["performance"].notna().any()
            ):
                avg_performance = df_j_filtered["performance"].mean()
            else:
                avg_performance = 0.0

            col_kpi1, col_kpi2, col_kpi3, col_kpi4 = st.columns(4)
            col_kpi1.metric(
                "Win-Rate",
                f"{win_rate:.1f}%",
                f"Gewinner: {winning_trades} / {total_trades}",
            )
            col_kpi2.metric("Ø Performance", f"{avg_performance:+.2f}%")
            col_kpi3.metric("Gesamt G/V", f"{total_g_v:+,.2f} €")
            col_kpi4.metric("Ø G/V pro Trade", f"{avg_g_v:+,.2f} €")

            st.divider()

            display_cols = [
                c
                for c in [
                    "Unternehmen",
                    "ticker",
                    "signaltype",
                    "einstieg_datum_zeit",
                    "ausstieg_datum_zeit",
                    "anzahl",
                    "einstiegskurs",
                    "ausstiegskurs",
                    "gesamtwert",
                    "performance",
                    "g_v",
                    "notiz",
                ]
                if c in df_j_filtered.columns
            ]

            st.dataframe(
                df_j_filtered[display_cols],
                column_config={
                    "Unternehmen": "Unternehmen",
                    "ticker": "Ticker",
                    "signaltype": "Mandat",
                    "einstieg_datum_zeit": "Einstieg",
                    "ausstieg_datum_zeit": "Ausstieg",
                    "anzahl": st.column_config.NumberColumn(
                        "Anzahl", format="%.4f"
                    ),
                    "einstiegskurs": st.column_config.NumberColumn(
                        "Einstiegskurs", format="%.2f €"
                    ),
                    "ausstiegskurs": st.column_config.NumberColumn(
                        "Ausstiegskurs", format="%.2f €"
                    ),
                    "gesamtwert": st.column_config.NumberColumn(
                        "Gesamtwert", format="%.2f €"
                    ),
                    "performance": st.column_config.NumberColumn(
                        "Performance", format="%.2f%%"
                    ),
                    "g_v": st.column_config.NumberColumn(
                        "Gewinn / Verlust (G/V)", format="%.2f €"
                    ),
                    "notiz": "Notiz / Lernkurve",
                },
                use_container_width=True,
            )
        else:
            st.info("Noch keine geschlossenen Trades im Journal erfasst.")
    except Exception as e:
        st.error(f"Fehler beim Laden des Journals: {e}")

# ==========================================
# TAB 3: POSITION ERÖFFNEN ODER SCHLIESSEN
# ==========================================
with tab_new_trade:
    action_mode = st.radio(
        "Aktion wählen:",
        [
            "Neue Position kaufen (BUY)",
            "Bestehende Position schließen (SELL)",
        ],
        horizontal=True,
    )
    st.divider()

    if action_mode == "Neue Position kaufen (BUY)":
        st.subheader("➕ Neue Position im Depot eröffnen")

        try:
            wl_res = (
                supabase.table("watchlist")
                .select("ticker, company_name")
                .execute()
            )
            watchlist_items = wl_res.data if wl_res.data else []
        except Exception:
            watchlist_items = []

        ticker_options = {}
        for item in watchlist_items:
            c_name = item.get("company_name", "N/A")
            t_sym = item["ticker"]
            ticker_options[f"{c_name} ({t_sym})"] = {
                "ticker": t_sym,
                "company_name": c_name,
            }

        with st.form("buy_form"):
            col_b1, col_b2 = st.columns(2)

            with col_b1:
                if ticker_options:
                    selected_display = st.selectbox(
                        "Unternehmen aus Watchlist wählen",
                        options=list(ticker_options.keys()),
                    )
                    b_ticker = ticker_options[selected_display]["ticker"]
                    b_company_name = ticker_options[selected_display][
                        "company_name"
                    ]
                else:
                    b_ticker = st.text_input(
                        "Ticker-Symbol (z.B. AAPL, GC=F)"
                    ).upper()
                    b_company_name = b_ticker

                b_depot = st.selectbox(
                    "Ziel-Depot", list(depot_tables.keys()), key="buy_depot"
                )

            with col_b2:
                b_shares = st.number_input(
                    "Anzahl",
                    min_value=0.0001,
                    value=1.0,
                    format="%.4f",
                    key="buy_shares",
                )
                b_price = st.number_input(
                    "Kaufpreis pro Einheit (€)",
                    min_value=0.01,
                    value=100.0,
                    format="%.2f",
                    key="buy_price",
                )

            col_d1, col_d2 = st.columns(2)
            with col_d1:
                b_date = st.date_input(
                    "Einstiegsdatum", value="today", key="buy_date"
                )
            with col_d2:
                b_time = st.time_input(
                    "Einstiegszeit", value=datetime.now().time(), key="buy_time"
                )

            submitted_buy = st.form_submit_button(
                "Position in Depot aufnehmen"
            )

            if submitted_buy:
                if b_ticker:
                    try:
                        b_timestamp = datetime.combine(
                            b_date, b_time
                        ).isoformat()
                        target_tbl = depot_tables[b_depot]
                        initial_val = b_shares * b_price

                        if not b_company_name or b_company_name == b_ticker:
                            try:
                                info = yf.Ticker(b_ticker).info
                                b_company_name = info.get(
                                    "longName", info.get("shortName", b_ticker)
                                )
                            except Exception:
                                b_company_name = b_ticker

                        supabase.table(target_tbl).insert({
                            "ticker": b_ticker,
                            "unternehmen": b_company_name,
                            "datum_einstieg": b_timestamp,
                            "anzahl": b_shares,
                            "buy_price": b_price,
                            "live_kurs": b_price,
                            "gesamtwert": initial_val,
                            "performance": 0.0,
                        }).execute()

                        st.success(
                            f"Position {b_company_name} ({b_ticker}) erfolgreich in `{b_depot}` eröffnet!"
                        )
                        st.rerun()
                    except Exception as e:
                        st.error(f"Fehler beim Speichern: {e}")
                else:
                    st.warning("Bitte Ticker eingeben.")

    else:
        st.subheader(
            "❌ Position schließen / Teilverkauf & ins Journal übertragen"
        )

        sell_depot = st.selectbox(
            "Aus welchem Depot wird verkauft?",
            list(depot_tables.keys()),
            key="sell_depot_select",
        )
        sell_tbl = depot_tables[sell_depot]

        try:
            res_open = supabase.table(sell_tbl).select("*").execute()
            open_pos = res_open.data

            if open_pos:
                pos_options = {}
                for p in open_pos:
                    comp = p.get("unternehmen", p["ticker"])
                    label = (
                        f"{comp} ({p['ticker']}) - {p['anzahl']} Stk. @"
                        f" {p['buy_price']}€ [ID: {p['id']}]"
                    )
                    pos_options[label] = p

                selected_pos_label = st.selectbox(
                    "Wähle die Position:", list(pos_options.keys())
                )
                chosen_pos = pos_options[selected_pos_label]

                with st.form("sell_form"):
                    col_s1, col_s2 = st.columns(2)
                    with col_s1:
                        s_price = st.number_input(
                            "Ausstiegspreis pro Einheit (€)",
                            min_value=0.01,
                            value=float(chosen_pos["buy_price"]),
                            format="%.2f",
                        )
                        s_shares_to_sell = st.number_input(
                            "Anzahl Anteile zum Verkaufen",
                            min_value=0.0001,
                            max_value=float(chosen_pos["anzahl"]),
                            value=float(chosen_pos["anzahl"]),
                            format="%.4f",
                        )
                    with col_s2:
                        s_date = st.date_input(
                            "Ausstiegsdatum", value="today"
                        )
                        s_time = st.time_input(
                            "Ausstiegszeit", value=datetime.now().time()
                        )

                    s_note = st.text_area(
                        "Notiz / Lernkurve (Warum wurde verkauft?):",
                        placeholder=(
                            "Z.B.: 'Teilgewinnmitnahme nach starkem Anstieg.'"
                        ),
                    )

                    submitted_sell = st.form_submit_button(
                        "Verkauf ausführen & ins Journal schreiben"
                    )

                    if submitted_sell:
                        s_timestamp = datetime.combine(
                            s_date, s_time
                        ).isoformat()
                        buy_p = float(chosen_pos["buy_price"])
                        total_shares_owned = float(chosen_pos["anzahl"])

                        exit_gesamtwert = s_shares_to_sell * s_price
                        performance_pct = (
                            ((s_price - buy_p) / buy_p) * 100
                            if buy_p > 0
                            else 0
                        )
                        trade_g_v = (s_price - buy_p) * s_shares_to_sell

                        position_unternehmen = chosen_pos.get(
                            "unternehmen", chosen_pos["ticker"]
                        )

                        supabase.table("trade_journal").insert({
                            "ticker": chosen_pos["ticker"],
                            "unternehmen": position_unternehmen,
                            "einstieg_datum_zeit": chosen_pos[
                                "datum_einstieg"
                            ],
                            "ausstieg_datum_zeit": s_timestamp,
                            "anzahl": s_shares_to_sell,
                            "einstiegskurs": buy_p,
                            "ausstiegskurs": s_price,
                            "gesamtwert": exit_gesamtwert,
                            "signaltype": sell_depot,
                            "performance": performance_pct,
                            "g_v": round(trade_g_v, 2),
                            "notiz": s_note,
                        }).execute()

                        if s_shares_to_sell >= total_shares_owned:
                            supabase.table(sell_tbl).delete().eq(
                                "id", chosen_pos["id"]
                            ).execute()
                            st.success(
                                f"Position für {position_unternehmen} ({chosen_pos['ticker']}) komplett geschlossen und ins Journal übertragen!"
                            )
                        else:
                            remaining_shares = (
                                total_shares_owned - s_shares_to_sell
                            )
                            remaining_gesamtwert = remaining_shares * buy_p

                            supabase.table(sell_tbl).update({
                                "anzahl": remaining_shares,
                                "gesamtwert": remaining_gesamtwert,
                            }).eq("id", chosen_pos["id"]).execute()
                            st.success(
                                f"Teilverkauf von {s_shares_to_sell} Anteilen {position_unternehmen} verbucht. Rest im Depot: {remaining_shares} Anteile."
                            )

                        st.rerun()
            else:
                st.info(
                    f"Keine offenen Positionen in `{sell_depot}` vorhanden."
                )

        except Exception as e:
            st.error(f"Fehler beim Verarbeiten des Verkaufs: {e}")