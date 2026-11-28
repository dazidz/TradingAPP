from datetime import datetime
import math
import statistics
import pandas as pd
from db import get_db_client
import yfinance as yf

# Verbindung zu Supabase via zentralem db-Modul
supabase = get_db_client()


def clean_float(val, default=0.0):
    """Konvertiert Werte in saubere, JSON-konforme Floats (keine NaN oder inf)."""
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return default
        return f
    except (TypeError, ValueError):
        return default


def calc_investing_style_fv(info: dict, preis: float, fcf_per_share: float, wachstum_pct: float) -> float:
    """
    Bildet den Investing.com Multi-Modell-Fair-Value nach (Konsens aus DCF, Multiples & Ertragswert).
    Nutzt den bereinigten Median/Durchschnitt der gültigen Teilmodelle.
    """
    models = []
    g = max(0.02, min(wachstum_pct / 100.0, 0.12))  # 2% bis 12% Wachstum

    # 1. DCF-Modell (5-Jahres-Projektion + Terminal Value, Diskontierung r = 9.5%, Terminal g = 2.5%)
    if fcf_per_share > 0:
        r = 0.095
        tg = 0.025
        pv_fcf = 0.0
        cf = fcf_per_share
        for year in range(1, 6):
            cf *= (1.0 + g)
            pv_fcf += cf / ((1.0 + r) ** year)
        terminal_val = (cf * (1.0 + tg)) / (r - tg)
        pv_terminal = terminal_val / ((1.0 + r) ** 5)
        models.append(pv_fcf + pv_terminal)

    # 2. Forward- & Trailing-KGV Multiple (konservativer Fair-P/E-Anchor = 16.5 + Wachstumsaufschlag)
    fair_pe = min(15.0 + (wachstum_pct * 0.5), 22.0)
    t_eps = clean_float(info.get("trailingEps"), 0.0)
    f_eps = clean_float(info.get("forwardEps"), 0.0)
    if t_eps > 0:
        models.append(t_eps * fair_pe)
    if f_eps > 0:
        models.append(f_eps * fair_pe)

    # 3. EV/EBITDA-Modell (Fair EV/EBITDA = 11.0 -> Equity Value = Fair EV + Cash - Debt)
    ebitda = clean_float(info.get("ebitda"), 0.0)
    shares = clean_float(info.get("sharesOutstanding"), 0.0)
    total_cash = clean_float(info.get("totalCash"), 0.0)
    total_debt = clean_float(info.get("totalDebt"), 0.0)
    if ebitda > 0 and shares > 0:
        fair_ev = ebitda * 11.0
        equity_val = fair_ev + total_cash - total_debt
        if equity_val > 0:
            models.append(equity_val / shares)

    # 4. Kurs-Umsatz-Multiple (P/S = 2.0 als konservativer Qualitäts-Benchmark)
    rev_per_share = clean_float(info.get("revenuePerShare"), 0.0)
    if rev_per_share <= 0:
        total_rev = clean_float(info.get("totalRevenue"), 0.0)
        if total_rev > 0 and shares > 0:
            rev_per_share = total_rev / shares
    if rev_per_share > 0:
        models.append(rev_per_share * 2.0)

    # 5. Kurs-Buchwert-Modell (P/B = 2.5 für substanzstarke Werte)
    book_val = clean_float(info.get("bookValue"), 0.0)
    if book_val > 0:
        models.append(book_val * 2.5)

    # Plausibilitätsfilter für Teilmodelle (keine negativen oder absurden Werte)
    valid_models = [m for m in models if (preis * 0.25) <= m <= (preis * 3.0)]

    if not valid_models:
        return preis

    # Investing nutzt einen Konsens aus den gültigen Teilmodellen (Mittelwert aus Median & Durchschnitt)
    med = statistics.median(valid_models)
    avg = statistics.mean(valid_models)
    inv_fv = (med + avg) / 2.0

    return max(preis * 0.3, min(inv_fv, preis * 2.5))


def fritz_run_daily_prep():
    print("🤖 Fritz übernimmt die Schicht und bereitet die Daten auf...")

    # 1. Watchlist aus Supabase laden
    try:
        response = supabase.table("watchlist").select("*").execute()
    except Exception as e:
        print(f"❌ Fehler beim Laden der Watchlist: {e}")
        return

    if not response.data:
        print("⚠️ Keine Watchlist-Einträge gefunden.")
        return

    df_watchlist = pd.DataFrame(response.data)
    df_watchlist.columns = [str(c).lower() for c in df_watchlist.columns]
    print(f"📊 {len(df_watchlist)} Zeilen aus watchlist geladen.")

    processed_results = []

    for _, row in df_watchlist.iterrows():
        ticker = (
            row.get("ticker")
            or row.get("symbol")
            or row.get("aktie")
        )
        if not ticker:
            continue

        ticker_clean = str(ticker).strip().upper()
        name = row.get("name") or row.get("company_name") or ticker_clean
        sektor = row.get("strategy_kategorie") or row.get("sector") or row.get("sektor") or "Standard"

        db_preis = clean_float(row.get("current_price") or row.get("aktueller_preis"), 0.0)
        eps = clean_float(row.get("eps"), 0.0)
        fcf_per_share = clean_float(row.get("fcf_je_aktie"), 0.0)

        preis = db_preis
        analyst_target = 0.0
        raw_growth = 0.05  # Standard: 5%
        info = {}

        try:
            stock = yf.Ticker(ticker_clean)
            info = stock.info or {}

            live_preis = clean_float(info.get("currentPrice") or info.get("regularMarketPrice"), 0.0)
            if live_preis > 0:
                preis = live_preis

            live_eps = clean_float(info.get("trailingEps") or info.get("forwardEps"), 0.0)
            if live_eps != 0:
                eps = live_eps

            # Analysten-Kursziel (targetMeanPrice) von yfinance abgreifen
            analyst_target = clean_float(info.get("targetMeanPrice"), 0.0)

            # Free Cash Flow je Aktie berechnen
            try:
                cf_stmt = stock.cashflow
                if cf_stmt is not None and not cf_stmt.empty:
                    op_cf = clean_float(cf_stmt.loc["Operating Cash Flow"].iloc[0], 0.0)
                    capex = abs(
                        clean_float(cf_stmt.loc["Capital Expenditure"].iloc[0], 0.0)
                        if "Capital Expenditure" in cf_stmt.index
                        else 0.0
                    )
                    shares = clean_float(info.get("sharesOutstanding"), 1.0)
                    if shares > 0:
                        fcf_per_share = (op_cf - capex) / shares
            except Exception:
                fc_flow = clean_float(info.get("freeCashflow"), 0.0)
                shares_out = clean_float(info.get("sharesOutstanding"), 0.0)
                if fc_flow != 0 and shares_out > 0:
                    fcf_per_share = fc_flow / shares_out

            if info.get("earningsGrowth"):
                raw_growth = clean_float(info.get("earningsGrowth"), 0.05)

        except Exception:
            pass

        if preis <= 0:
            continue

        # --- 1. WACHSTUM SAUBER DECKELN (CAP BEI MAX 12% p.a.) ---
        wachstum = max(0.0, min(raw_growth * 100, 12.0))

        # --- 2. GRAHAM-FORMEL MIT KGV-CAP ---
        graham_multiplier = min(8.5 + (2 * wachstum), 30.0)
        graham = eps * graham_multiplier if eps > 0 else preis

        # --- 3. BUFFETT OWNER EARNINGS (FCF-Ansatz) ---
        buffett = (fcf_per_share / 0.10) if fcf_per_share > 0 else graham

        # --- 4. BESTEHENDES HYBRID-MODELL ---
        if analyst_target > 0:
            fundamentaler_wert = (graham * 0.6) + (buffett * 0.4)
            fair_value = (fundamentaler_wert * 0.7) + (analyst_target * 0.3)
        else:
            fair_value = (graham * 0.6) + (buffett * 0.4)

        max_allowed_fv = preis * 2.5
        min_allowed_fv = preis * 0.3
        fair_value = max(min_allowed_fv, min(fair_value, max_allowed_fv))

        # --- 5. INVESTING-STYLE MULTI-MODELL FAIR VALUE ---
        investing_fv = calc_investing_style_fv(info, preis, fcf_per_share, wachstum)

        # Werte final absichern gegen NaN / inf
        preis = clean_float(preis, 0.0)
        fair_value = clean_float(fair_value, preis)
        investing_fv = clean_float(investing_fv, fair_value)
        potential = clean_float(((fair_value - preis) / preis) * 100, 0.0)
        eps = clean_float(eps, 0.0)
        fcf_per_share = clean_float(fcf_per_share, 0.0)

        # Status festlegen
        if potential >= 30:
            status = "🟢 Stark Unterbewertet"
        elif potential >= 10:
            status = "🟢 Unterbewertet"
        elif potential >= -15:
            status = "🟡 Fair Bewertet"
        else:
            status = "🔴 Überbewertet"

        processed_results.append({
            "ticker": ticker_clean,
            "name": str(name),
            "sektor": str(sektor),
            "aktueller_preis": round(preis, 2),
            "fair_value": round(fair_value, 2),
            "investing_fair_value": round(investing_fv, 2),
            "potential_pct": round(potential, 1),
            "status": status,
            "eps": round(eps, 2),
            "fcf_aktie": round(fcf_per_share, 2),
            "updated_at": datetime.now().isoformat(),
        })

    # 2. In die Supabase-Cache-Tabelle schreiben (in Chunks von 500)
    if processed_results:
        try:
            supabase.table("fair_value_cache").delete().neq(
                "ticker", "DUMMY"
            ).execute()

            chunk_size = 500
            for i in range(0, len(processed_results), chunk_size):
                chunk = processed_results[i : i + chunk_size]
                supabase.table("fair_value_cache").insert(chunk).execute()

            print(
                f"✅ Fritz hat {len(processed_results)} Titel inklusive Investing-Fair-Value aufbereitet!"
            )
        except Exception as e:
            print(f"❌ Fehler beim Speichern durch Fritz in Supabase: {e}")
    else:
        print("⚠️ Keine berechneten Ergebnisse zum Speichern vorhanden.")


if __name__ == "__main__":
    fritz_run_daily_prep()