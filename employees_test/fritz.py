from datetime import datetime
import math
import statistics
import pandas as pd
from db import get_db_client
import yfinance as yf

# Verbindung zu Supabase via zentralem db-Modul
supabase = get_db_client()

_FX_CACHE = {}


def clean_float(val, default=0.0):
    """Konvertiert Werte in saubere, JSON-konforme Floats (keine NaN oder inf)."""
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return default
        return f
    except (TypeError, ValueError):
        return default


def is_bank_or_financial(sector_raw: str, info: dict) -> bool:
    s = str(sector_raw or "").lower()
    ind = str((info or {}).get("industry") or "").lower()
    sec = str((info or {}).get("sector") or "").lower()
    combined = f"{s} {sec} {ind}"
    return any(
        k in combined
        for k in [
            "bank",
            "financial",
            "insurance",
            "credit",
            "capital markets",
            "asset management",
        ]
    )


def is_growth_tech(sector_raw: str, info: dict) -> bool:
    s = str(sector_raw or "").lower()
    ind = str((info or {}).get("industry") or "").lower()
    sec = str((info or {}).get("sector") or "").lower()
    combined = f"{s} {sec} {ind}"
    return any(
        k in combined
        for k in [
            "tech",
            "semi",
            "software",
            "internet",
            "interactive media",
            "cloud",
            "ai",
        ]
    )


def get_fx_rate(from_curr: str, to_curr: str) -> float:
    """Holt den Wechselkurs von Bilanzwährung (from_curr) in Handelswährung (to_curr)."""
    f_c = str(from_curr or "").strip().upper()
    t_c = str(to_curr or "").strip().upper()
    if not f_c or not t_c or f_c == t_c:
        return 1.0

    if t_c == "GBP" and from_curr == "GBp":
        return 0.01
    if f_c == "GBP" and to_curr == "GBp":
        return 100.0

    pair = f"{f_c}{t_c}=X"
    if pair in _FX_CACHE:
        return _FX_CACHE[pair]

    try:
        fx_ticker = yf.Ticker(pair)
        hist = fx_ticker.history(period="1d")
        if not hist.empty:
            rate = clean_float(hist["Close"].iloc[-1], 1.0)
            if rate > 0:
                _FX_CACHE[pair] = rate
                return rate
    except Exception:
        pass

    _FX_CACHE[pair] = 1.0
    return 1.0


def get_sector_factor(sector_raw: str, info: dict = None) -> float:
    if is_bank_or_financial(sector_raw, info or {}):
        return 0.60
    if is_growth_tech(sector_raw, info or {}):
        return 1.15
    s = str(sector_raw or "").lower()
    if any(
        k in s
        for k in [
            "auto",
            "cyclical",
            "steel",
            "material",
            "industrial",
            "energy",
        ]
    ):
        return 0.65
    if any(
        k in s
        for k in ["utilit", "real estate", "telecom", "communication"]
    ):
        return 0.75
    if any(k in s for k in ["health", "biotech"]):
        return 1.05
    return 0.85


def calc_buffett_fv(
    info: dict,
    preis: float,
    eps: float,
    fcf_per_share: float,
    wachstum_pct: float,
    fx_rate: float,
    sector_factor: float,
    bank_mode: bool = False,
) -> float:
    """
    Streng nach Buffett-Kriterien:
    - Fokus auf Owner Earnings / nachhaltigen Free Cash Flow & Eigenkapitalrendite (ROE)
    - Konservativer Rendite-/Diskontierungsanspruch (keine Analystenziele)
    - Bei Banken/Versicherungen kein FCF-Modell, sondern konservativer Eigenkapital-/Buchwert- & Ertragsansatz
    """
    roe = clean_float((info or {}).get("returnOnEquity"), 0.0)
    if 0 < roe < 1.0:
        roe_pct = roe * 100.0
    elif roe >= 1.0:
        roe_pct = roe
    else:
        roe_pct = 10.0

    book_val = clean_float((info or {}).get("bookValue"), 0.0) * fx_rate

    if bank_mode:
        # Buffett bei Banken: dauerhafte ROE (>=12% stark, <10% schwach) + konservativer KBV-Anker
        pb_mult = max(0.75, min(0.85 + (roe_pct - 10.0) * 0.03, 1.35))
        candidates = []
        if book_val > 0:
            candidates.append(book_val * pb_mult)
        if eps > 0:
            candidates.append(eps * 9.5)
        if not candidates:
            return preis
        buffett_val = statistics.mean(candidates)
        return max(preis * 0.5, min(buffett_val, preis * 1.4))

    # Konservatives Wachstums-Cap für Buffett (max. 10% p.a.)
    g_buffett = max(0.0, min(wachstum_pct / 100.0, 0.10))
    # Diskontierungs-/Zielrendite: strenger als Markt (mind. 10%, bei Zyklikern 11.5%)
    discount_rate = 0.115 if sector_factor < 0.75 else 0.10
    term_growth = min(g_buffett * 0.4, 0.03)

    candidates = []

    # 1. Owner-Earnings-DCF (7 Jahre Cashflow + konservativer Terminal Value)
    if fcf_per_share > 0:
        pv_fcf = 0.0
        cf = fcf_per_share
        for year in range(1, 8):
            cf *= 1.0 + g_buffett
            pv_fcf += cf / ((1.0 + discount_rate) ** year)
        terminal_val = (cf * (1.0 + term_growth)) / max(
            0.03, discount_rate - term_growth
        )
        pv_terminal = terminal_val / ((1.0 + discount_rate) ** 7)
        candidates.append(pv_fcf + pv_terminal)

    # 2. Konservative Gewinn-Kapitalisierung (nur bei solider ROE >= 12% und positivem EPS)
    if eps > 0 and roe_pct >= 10.0:
        cap_pe = max(9.0, min(11.0 + (g_buffett * 100.0) * 0.6, 18.0))
        candidates.append(eps * cap_pe)

    if not candidates:
        return preis

    buffett_fv = statistics.mean(candidates)
    # Sicherheitsmarge / Begrenzung gegen extreme Übertreibungen
    return max(preis * 0.45, min(buffett_fv, preis * 1.75))


def calc_investing_style_fv(
    info: dict,
    preis: float,
    fcf_per_share: float,
    wachstum_pct: float,
    fx_rate: float,
    sector_factor: float,
    bank_mode: bool = False,
    growth_tech: bool = False,
) -> float:
    """
    Kalibriertes Multi-Modell im Stil von Investing (DCF, KGV, EV/EBITDA, KBV)
    anhand der bisherigen Stichproben.
    """
    models = []
    max_g = 0.18 if growth_tech else 0.15
    g = max(0.02, min(wachstum_pct / 100.0, max_g))

    t_eps = clean_float(info.get("trailingEps"), 0.0) * fx_rate
    f_eps = clean_float(info.get("forwardEps"), 0.0) * fx_rate
    book_val = clean_float(info.get("bookValue"), 0.0) * fx_rate

    if bank_mode:
        bank_pe = max(8.0, min(9.5 + wachstum_pct * 0.15, 11.5))
        if t_eps > 0:
            models.append(t_eps * bank_pe)
        if f_eps > 0:
            models.append(f_eps * bank_pe)
            models.append(f_eps * bank_pe)
        if book_val > 0:
            models.append(book_val * 1.05)

        valid_models = [m for m in models if (preis * 0.5) <= m <= (preis * 1.45)]
        if not valid_models:
            return preis
        inv_fv = (statistics.median(valid_models) * 0.6) + (
            statistics.mean(valid_models) * 0.4
        )
        return max(preis * 0.6, min(inv_fv, preis * 1.35))

    if fcf_per_share > 0:
        r = 0.09 if growth_tech else 0.10
        tg = 0.03 if growth_tech else 0.025
        pv_fcf = 0.0
        cf = fcf_per_share
        for year in range(1, 6):
            cf *= 1.0 + g
            pv_fcf += cf / ((1.0 + r) ** year)
        terminal_val = (cf * (1.0 + tg)) / (r - tg)
        pv_terminal = terminal_val / ((1.0 + r) ** 5)
        dcf_val = (pv_fcf + pv_terminal) * (0.85 + 0.15 * sector_factor)
        models.append(dcf_val)

    max_pe = 30.0 if growth_tech else 24.0
    base_pe = (14.5 + (wachstum_pct * 0.65)) * sector_factor
    fair_pe = max(7.5, min(base_pe, max_pe))
    if t_eps > 0:
        models.append(t_eps * fair_pe)
    if f_eps > 0:
        models.append(f_eps * fair_pe)
        models.append(f_eps * fair_pe)

    ebitda = clean_float(info.get("ebitda"), 0.0) * fx_rate
    shares = clean_float(info.get("sharesOutstanding"), 0.0)
    total_cash = clean_float(info.get("totalCash"), 0.0) * fx_rate
    total_debt = clean_float(info.get("totalDebt"), 0.0) * fx_rate
    if ebitda > 0 and shares > 0:
        max_ev = 18.0 if growth_tech else 14.0
        fair_ev_mult = max(6.0, min(11.5 * sector_factor, max_ev))
        fair_ev = ebitda * fair_ev_mult
        equity_val = fair_ev + total_cash - total_debt
        if equity_val > 0:
            models.append(equity_val / shares)

    if book_val > 0:
        max_pb = 4.5 if growth_tech else 2.5
        fair_pb = max(0.85, min(2.0 * sector_factor, max_pb))
        models.append(book_val * fair_pb)

    valid_models = [m for m in models if (preis * 0.45) <= m <= (preis * 2.2)]
    if not valid_models:
        return preis

    med = statistics.median(valid_models)
    avg = statistics.mean(valid_models)
    inv_fv = (med * 0.5) + (avg * 0.5)
    return max(preis * 0.5, min(inv_fv, preis * 1.9))


def fritz_run_daily_prep():
    print("🤖 Fritz übernimmt die Schicht und bereitet die Daten auf...")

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
        ticker = row.get("ticker") or row.get("symbol") or row.get("aktie")
        if not ticker:
            continue

        ticker_clean = str(ticker).strip().upper()
        name = row.get("name") or row.get("company_name") or ticker_clean
        sektor = (
            row.get("sector")
            or row.get("sektor")
            or row.get("strategy_kategorie")
            or "Standard"
        )

        db_preis = clean_float(
            row.get("current_price") or row.get("aktueller_preis"), 0.0
        )
        eps = clean_float(row.get("eps"), 0.0)
        fcf_per_share = clean_float(row.get("fcf_je_aktie"), 0.0)

        preis = db_preis
        raw_growth = 0.05
        info = {}
        trade_curr = "EUR"
        fx_rate = 1.0

        try:
            stock = yf.Ticker(ticker_clean)
            info = stock.info or {}

            trade_curr = str(info.get("currency") or "EUR").strip().upper()
            fin_curr = str(info.get("financialCurrency") or trade_curr).strip().upper()
            fx_rate = get_fx_rate(fin_curr, trade_curr)

            live_preis = clean_float(
                info.get("currentPrice") or info.get("regularMarketPrice"), 0.0
            )
            if live_preis <= 0:
                hist = stock.history(period="2d")
                if not hist.empty:
                    live_preis = clean_float(hist["Close"].iloc[-1], 0.0)
            if live_preis > 0:
                preis = live_preis

            live_eps = clean_float(
                info.get("trailingEps") or info.get("forwardEps"), 0.0
            )
            if live_eps != 0:
                eps = live_eps * fx_rate

            if info.get("sector"):
                sektor = str(info.get("sector"))

            if not is_bank_or_financial(sektor, info):
                fcf_from_stmt = 0.0
                fcf_from_info = 0.0
                shares_out = clean_float(info.get("sharesOutstanding"), 0.0)

                try:
                    cf_stmt = stock.cashflow
                    if cf_stmt is not None and not cf_stmt.empty:
                        op_cf = clean_float(
                            cf_stmt.loc["Operating Cash Flow"].iloc[0], 0.0
                        )
                        capex = abs(
                            clean_float(
                                cf_stmt.loc["Capital Expenditure"].iloc[0], 0.0
                            )
                            if "Capital Expenditure" in cf_stmt.index
                            else 0.0
                        )
                        if shares_out > 0:
                            fcf_from_stmt = ((op_cf - capex) / shares_out) * fx_rate
                except Exception:
                    pass

                fc_flow = clean_float(info.get("freeCashflow"), 0.0)
                if fc_flow != 0 and shares_out > 0:
                    fcf_from_info = (fc_flow / shares_out) * fx_rate

                if fcf_from_stmt > 0 and fcf_from_info > 0:
                    fcf_per_share = max(fcf_from_stmt, fcf_from_info)
                elif fcf_from_info > 0:
                    fcf_per_share = fcf_from_info
                elif fcf_from_stmt > 0:
                    fcf_per_share = fcf_from_stmt
            else:
                fcf_per_share = 0.0

            if info.get("earningsGrowth"):
                raw_growth = clean_float(info.get("earningsGrowth"), 0.05)

        except Exception:
            pass

        if preis <= 0:
            continue

        bank_mode = is_bank_or_financial(sektor, info)
        growth_tech = is_growth_tech(sektor, info)
        sec_factor = get_sector_factor(sektor, info)

        max_growth_pct = 18.0 if growth_tech else 12.0
        wachstum = max(0.0, min(raw_growth * 100, max_growth_pct))

        # 1. Strenger Buffett-Fair-Value (fair_value)
        fair_value = calc_buffett_fv(
            info=info,
            preis=preis,
            eps=eps,
            fcf_per_share=fcf_per_share,
            wachstum_pct=wachstum,
            fx_rate=fx_rate,
            sector_factor=sec_factor,
            bank_mode=bank_mode,
        )

        # 2. Investing-Multi-Modell Fair Value (investing_fair_value)
        investing_fv = calc_investing_style_fv(
            info=info,
            preis=preis,
            fcf_per_share=fcf_per_share,
            wachstum_pct=wachstum,
            fx_rate=fx_rate,
            sector_factor=sec_factor,
            bank_mode=bank_mode,
            growth_tech=growth_tech,
        )

        preis = clean_float(preis, 0.0)
        fair_value = clean_float(fair_value, preis)
        investing_fv = clean_float(investing_fv, fair_value)
        potential = clean_float(((fair_value - preis) / preis) * 100, 0.0)
        eps = clean_float(eps, 0.0)
        fcf_per_share = clean_float(fcf_per_share, 0.0)

        if potential >= 25:
            status = "🟢 Stark Unterbewertet"
        elif potential >= 8:
            status = "🟢 Unterbewertet"
        elif potential >= -12:
            status = "🟡 Fair Bewertet"
        else:
            status = "🔴 Überbewertet"

        processed_results.append({
            "ticker": ticker_clean,
            "name": str(name),
            "sektor": str(sektor),
            "waehrung": trade_curr,
            "aktueller_preis": round(preis, 2),
            "fair_value": round(fair_value, 2),
            "investing_fair_value": round(investing_fv, 2),
            "potential_pct": round(potential, 1),
            "status": status,
            "eps": round(eps, 2),
            "fcf_aktie": round(fcf_per_share, 2),
            "updated_at": datetime.now().isoformat(),
        })

    print("Anzahl Ergebnisse:", len(processed_results))
    if processed_results:
        for sample in processed_results:
            if sample["ticker"] in (
                "GOOGL",
                "BNP.PA",
                "BMW.DE",
                "MU",
                "9988.HK",
                "5471.T",
                "DTE.DE",
            ):
                print("Check:", sample)

    if processed_results:
        try:
            supabase.table("fair_value_cache").delete().neq("ticker", "DUMMY").execute()

            chunk_size = 500
            for i in range(0, len(processed_results), chunk_size):
                chunk = processed_results[i : i + chunk_size]
                try:
                    supabase.table("fair_value_cache").insert(chunk).execute()
                except Exception:
                    sanitized = [
                        {k: v for k, v in item.items() if k != "waehrung"}
                        for item in chunk
                    ]
                    supabase.table("fair_value_cache").insert(sanitized).execute()

            print(
                f"✅ Fritz hat {len(processed_results)} Titel mit Buffett-FV & Investing-FV aufbereitet!"
            )
        except Exception as e:
            print(f"❌ Fehler beim Speichern durch Fritz in Supabase: {e}")
    else:
        print("⚠️ Keine berechneten Ergebnisse zum Speichern vorhanden.")


if __name__ == "__main__":
    fritz_run_daily_prep()