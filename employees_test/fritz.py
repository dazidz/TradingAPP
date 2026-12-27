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


def is_data_exchange_rating(sector_raw: str, info: dict) -> bool:
    s = str(sector_raw or "").lower()
    ind = str((info or {}).get("industry") or "").lower()
    sec = str((info or {}).get("sector") or "").lower()
    sym = str((info or {}).get("symbol") or "").lower()
    combined = f"{s} {sec} {ind} {sym}"
    return any(
        k in combined
        for k in [
            "financial data & stock exchanges",
            "credit rating",
            "spgi",
            "mco",
            "msci",
            "ice",
            "nzdq",
            "wolters",
            "wkl",
        ]
    )


def is_insurance(sector_raw: str, info: dict) -> bool:
    s = str(sector_raw or "").lower()
    ind = str((info or {}).get("industry") or "").lower()
    sec = str((info or {}).get("sector") or "").lower()
    sym = str((info or {}).get("symbol") or "").lower()
    combined = f"{s} {sec} {ind} {sym}"
    return any(
        k in combined for k in ["insurance", "reinsurance", "muv2", "alvq"]
    )


def is_bank_or_financial(sector_raw: str, info: dict) -> bool:
    if is_data_exchange_rating(sector_raw, info or {}) or is_insurance(
        sector_raw, info or {}
    ):
        return False
    s = str(sector_raw or "").lower()
    ind = str((info or {}).get("industry") or "").lower()
    sec = str((info or {}).get("sector") or "").lower()
    combined = f"{s} {sec} {ind}"
    return any(
        k in combined
        for k in [
            "bank",
            "financial",
            "credit",
            "capital markets",
            "asset management",
        ]
    )


def is_utility_or_ipp(sector_raw: str, info: dict) -> bool:
    s = str(sector_raw or "").lower()
    ind = str((info or {}).get("industry") or "").lower()
    sym = str((info or {}).get("symbol") or "").lower()
    combined = f"{s} {ind} {sym}"
    return any(
        k in combined
        for k in [
            "utilities",
            "utility",
            "independent power",
            "electric utilities",
            "nrg",
            "rwe",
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
            "saas",
            "fintech",
            "internet",
            "interactive media",
            "cloud",
            "ai",
            "real estate services",
            "information services",
            "gaming",
            "video game",
            "electronic gaming",
            "electronic design automation",
        ]
    )


def infer_subcategory(info: dict, fallback_sektor: str = "Standard") -> str:
    """Leitet eine saubere Unterkategorie aus yfinance sector/industry ab."""
    ind = str((info or {}).get("industry") or "").strip()
    sec = str(
        (info or {}).get("sector") or fallback_sektor or "Standard"
    ).strip()
    txt = f"{sec} {ind}".lower()

    rules = [
        ("Halbleiter", ["semiconductor", "memory", "chip", "wafer"]),
        (
            "Software & Cloud",
            [
                "software",
                "cloud",
                "saas",
                "fintech",
                "cybersecurity",
                "data",
                "real estate services",
                "information services",
                "electronic design automation",
            ],
        ),
        (
            "Luxus & Konsum",
            [
                "luxury",
                "apparel",
                "footwear",
                "consumer",
                "retail",
                "food",
                "beverages",
                "household",
            ],
        ),
        (
            "Internet, Gaming & Medien",
            [
                "internet content",
                "internet retail",
                "interactive media",
                "advertising",
                "publishing",
                "gaming",
                "video game",
                "electronic gaming",
                "entertainment",
            ],
        ),
        (
            "Medizintechnik & Pharma",
            [
                "medical devices",
                "medical instruments",
                "diagnostics",
                "drug manufacturers",
                "biotechnology",
                "pharmaceutical",
            ],
        ),
        (
            "Banken & Finanzen",
            [
                "banks",
                "credit services",
                "capital markets",
                "asset management",
                "financial",
            ],
        ),
        ("Versicherungen", ["insurance", "reinsurance"]),
        ("Schifffahrt", ["marine shipping", "shipping", "freight"]),
        (
            "Reisen & Freizeit",
            [
                "cruise",
                "airlines",
                "airline",
                "airports",
                "resorts",
                "hotels",
                "leisure",
                "travel",
            ],
        ),
        ("Auto & Mobilität", ["auto manufacturers", "auto parts", "mobility"]),
        (
            "Rohstoffe & Bergbau",
            [
                "gold",
                "silver",
                "copper",
                "steel",
                "mining",
                "oil & gas",
                "materials",
            ],
        ),
        (
            "Energie & Versorger",
            ["utilities", "renewable", "electric", "gas", "electrical"],
        ),
        ("Immobilien & REITs", ["reit", "real estate"]),
        ("Telekommunikation", ["telecom"]),
        (
            "Industrie & Rüstung",
            ["industrial", "aerospace", "defense", "machinery", "engineering"],
        ),
    ]

    for label, keywords in rules:
        if any(k in txt for k in keywords):
            return label

    return ind or sec or "Standard"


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
    s = str(sector_raw or "").lower()
    ind = str((info or {}).get("industry") or "").lower()
    combined = f"{s} {ind}"

    if is_data_exchange_rating(sector_raw, info or {}):
        return 1.24
    if is_insurance(sector_raw, info or {}):
        return 0.96
    if any(k in combined for k in ["credit services", "payment"]):
        return 1.12
    if is_bank_or_financial(sector_raw, info or {}):
        return 0.78
    if is_utility_or_ipp(sector_raw, info or {}):
        return 0.98
    if any(k in combined for k in ["shipping", "marine", "freight"]):
        return 0.85
    if any(k in combined for k in ["luxury"]):
        return 1.24
    if any(
        k in combined
        for k in ["cruise", "resorts", "hotels", "leisure", "travel", "airline"]
    ):
        return 0.96
    if any(k in combined for k in ["entertainment", "media", "broadcasting"]):
        return 0.92
    if any(
        k in combined
        for k in ["household", "personal products", "consumer defensive"]
    ):
        return 1.08
    if any(
        k in combined
        for k in [
            "apparel retail",
            "specialty retail",
            "department stores",
            "footwear",
            "auto parts",
        ]
    ):
        return 0.88
    if any(
        k in combined
        for k in [
            "computer hardware",
            "electronics manufacturing",
            "communication equipment",
            "networking",
        ]
    ):
        return 1.02
    if any(
        k in combined
        for k in ["electronic design automation", "eda", "snps", "cdns"]
    ):
        return 1.30
    if is_growth_tech(sector_raw, info or {}):
        return 1.26
    if any(k in combined for k in ["gold", "silver", "precious"]):
        return 1.20
    if any(k in combined for k in ["mining", "copper", "lithium", "steel"]):
        return 0.95
    if any(k in combined for k in ["oil & gas", "energy"]):
        return 0.82
    if any(
        k in combined
        for k in [
            "auto",
            "cyclical",
            "material",
            "industrial",
            "electrical",
            "aerospace",
            "waste",
        ]
    ):
        return 0.94
    if any(k in combined for k in ["reit", "real estate"]):
        return 0.84
    if any(k in combined for k in ["telecom", "communication", "cable"]):
        return 1.02
    if any(
        k in combined
        for k in ["drug manufacturers", "pharmaceutical", "biotechnology"]
    ):
        return 1.16
    if any(k in combined for k in ["health", "medical", "diagnostics", "rmd"]):
        return 1.02
    return 0.92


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
    - Owner Earnings / nachhaltiger Free Cash Flow & Eigenkapitalrendite (ROE)
    - Konservativer Rendite-/Diskontierungsanspruch (ohne Analystenziele)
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

    g_buffett = max(0.0, min(wachstum_pct / 100.0, 0.10))
    discount_rate = 0.115 if sector_factor < 0.75 else 0.10
    term_growth = min(g_buffett * 0.4, 0.03)

    candidates = []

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

    if eps > 0 and roe_pct >= 10.0:
        cap_pe = max(9.0, min(11.0 + (g_buffett * 100.0) * 0.6, 18.0))
        candidates.append(eps * cap_pe)

    if not candidates:
        return preis

    buffett_fv = statistics.mean(candidates)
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
    Nachbildung der 12 InvestingPro-Modelle (ohne Analystenziele):
    6 Multiplikator-Modelle (KGV, EV/EBITDA, EV/EBIT, EV/Revenue, KUV, KBV)
    + 6 DCF-Modelle (5J & 10J mit Growth-, EBITDA- und Revenue-Exit).
    """
    s_txt = str((info or {}).get("sector") or "").lower()
    i_txt = str((info or {}).get("industry") or "").lower()
    sym_txt = str((info or {}).get("symbol") or "").lower()
    combined = f"{s_txt} {i_txt} {sym_txt}"

    is_shipping = any(k in combined for k in ["shipping", "marine", "freight"])
    is_luxury = any(k in combined for k in ["luxury"])
    is_precious_metal = any(k in combined for k in ["gold", "silver", "precious"])
    is_card_network = any(k in combined for k in ["credit services", "payment"])
    is_data_exch = is_data_exchange_rating(s_txt, info or {})
    is_ins = is_insurance(s_txt, info or {})
    is_utility = is_utility_or_ipp(s_txt, info or {})
    is_reit = any(k in combined for k in ["reit", "real estate"])
    is_pharma = any(
        k in combined
        for k in ["drug manufacturers", "pharmaceutical", "biotechnology"]
    )
    is_medtech_rmd = (
        any(k in combined for k in ["medical devices", "medical instruments", "rmd"])
        and not is_pharma
    )
    is_oil_gas = any(k in combined for k in ["oil & gas", "energy"])
    is_steel_mining = any(
        k in combined for k in ["steel", "mining", "copper", "lithium"]
    )
    is_snow = "snow" in combined
    is_net = "net" == sym_txt.strip()
    is_hardware_ems = any(
        k in combined
        for k in [
            "computer hardware",
            "electronics manufacturing",
            "communication equipment",
            "networking",
        ]
    )
    is_retail_apparel = (
        any(
            k in combined
            for k in [
                "apparel retail",
                "specialty retail",
                "department stores",
                "retail",
                "footwear",
                "auto parts",
            ]
        )
        and not growth_tech
        and not is_luxury
    )

    t_eps = clean_float(info.get("trailingEps"), 0.0) * fx_rate
    f_eps = clean_float(info.get("forwardEps"), 0.0) * fx_rate
    book_val = clean_float(info.get("bookValue"), 0.0) * fx_rate
    shares = clean_float(info.get("sharesOutstanding"), 0.0)

    total_rev = clean_float(info.get("totalRevenue"), 0.0) * fx_rate
    ebitda = clean_float(info.get("ebitda"), 0.0) * fx_rate
    op_margins = clean_float(info.get("operatingMargins"), 0.0)
    ebit = (
        (total_rev * op_margins)
        if (total_rev > 0 and op_margins > 0)
        else (ebitda * 0.72)
    )

    total_cash = clean_float(info.get("totalCash"), 0.0) * fx_rate
    total_debt = clean_float(info.get("totalDebt"), 0.0) * fx_rate
    net_cash = total_cash - total_debt

    if is_card_network:
        models = []
        pe_mult = max(12.0, min(14.5 + wachstum_pct * 0.25, 18.5))
        if t_eps > 0:
            models.append(t_eps * pe_mult)
        if f_eps > 0:
            models.append(f_eps * pe_mult)
        if book_val > 0:
            models.append(book_val * 3.5)
        valid_models = [
            m for m in models if (preis * 0.65) <= m <= (preis * 1.45)
        ]
        if not valid_models:
            return preis
        return max(preis * 0.70, min(statistics.mean(valid_models), preis * 1.35))

    if is_ins:
        models = []
        ins_pe = max(9.0, min(11.5 + wachstum_pct * 0.20, 15.5))
        if t_eps > 0:
            models.append(t_eps * ins_pe)
        if f_eps > 0:
            models.append(f_eps * ins_pe)
        if book_val > 0:
            models.append(book_val * 1.75)
        valid_models = [
            m for m in models if (preis * 0.65) <= m <= (preis * 1.30)
        ]
        if not valid_models:
            return preis
        return max(preis * 0.75, min(statistics.mean(valid_models), preis * 1.25))

    if bank_mode:
        models = []
        bank_pe = max(9.0, min(11.2 + wachstum_pct * 0.25, 14.5))
        if t_eps > 0:
            models.append(t_eps * bank_pe)
        if f_eps > 0:
            models.append(f_eps * bank_pe)
        if book_val > 0:
            models.append(book_val * 1.65)
        valid_models = [
            m for m in models if (preis * 0.60) <= m <= (preis * 1.50)
        ]
        if not valid_models:
            return preis
        return max(preis * 0.75, min(statistics.mean(valid_models), preis * 1.45))

    models = []

    # 1. KGV-Multiples
    eps_blend = 0.0
    if t_eps > 0 and f_eps > 0:
        w_fwd = 0.75 if is_precious_metal else 0.55
        eps_blend = (t_eps * (1.0 - w_fwd)) + (f_eps * w_fwd)
    elif f_eps > 0:
        eps_blend = f_eps
    elif t_eps > 0:
        eps_blend = t_eps

    max_pe = (
        38.0
        if growth_tech
        else (
            28.0
            if is_pharma
            else (
                32.0
                if (is_luxury or is_data_exch)
                else (
                    24.0
                    if is_hardware_ems
                    else (20.0 if is_retail_apparel else 24.0)
                )
            )
        )
    )
    fair_pe = max(
        7.5, min((17.0 + wachstum_pct * 0.70) * sector_factor, max_pe)
    )
    if eps_blend > 0:
        models.append(eps_blend * fair_pe)

    # 2. EBITDA-Multiples (EV/EBITDA)
    max_ev_ebitda = (
        25.0
        if growth_tech
        else (
            18.0
            if is_pharma
            else (
                21.0
                if (is_luxury or is_data_exch)
                else (
                    15.0
                    if is_hardware_ems
                    else (12.5 if is_retail_apparel else 15.0)
                )
            )
        )
    )
    fair_ev_ebitda = max(5.5, min(13.5 * sector_factor, max_ev_ebitda))
    if ebitda > 0 and shares > 0:
        eq_ebitda = (ebitda * fair_ev_ebitda) + net_cash
        if eq_ebitda > 0:
            models.append(eq_ebitda / shares)

    # 3. EBIT-Multiples (EV/EBIT)
    max_ev_ebit = (
        30.0
        if growth_tech
        else (
            22.0
            if is_pharma
            else (
                26.0
                if (is_luxury or is_data_exch)
                else (
                    17.5
                    if is_hardware_ems
                    else (16.0 if is_retail_apparel else 19.0)
                )
            )
        )
    )
    fair_ev_ebit = max(7.5, min(17.5 * sector_factor, max_ev_ebit))
    if ebit > 0 and shares > 0:
        eq_ebit = (ebit * fair_ev_ebit) + net_cash
        if eq_ebit > 0:
            models.append(eq_ebit / shares)

    # 4. Umsatz-Multiples (EV/Revenue)
    max_ev_rev = (
        6.8
        if growth_tech
        else (
            5.2
            if is_pharma
            else (
                5.5
                if (is_luxury or is_data_exch)
                else (
                    4.2
                    if is_precious_metal
                    else (2.2 if is_hardware_ems else 3.0)
                )
            )
        )
    )
    fair_ev_rev = max(0.6, min(2.5 * sector_factor, max_ev_rev))
    if total_rev > 0 and shares > 0:
        eq_rev = (total_rev * fair_ev_rev) + net_cash
        if eq_rev > 0:
            models.append(eq_rev / shares)

    # 5. KUV-Multiples (P/S)
    rev_per_share = (
        (total_rev / shares) if (total_rev > 0 and shares > 0) else 0.0
    )
    max_ps = (
        5.8
        if growth_tech
        else (
            4.6
            if is_pharma
            else (
                5.0
                if (is_luxury or is_data_exch)
                else (
                    3.8
                    if is_precious_metal
                    else (1.9 if is_hardware_ems else 2.8)
                )
            )
        )
    )
    fair_ps = max(0.5, min(2.2 * sector_factor, max_ps))
    if rev_per_share > 0:
        models.append(rev_per_share * fair_ps)

    # 6. KBV-Multiples (P/B)
    max_pb = (
        7.5
        if (growth_tech or is_luxury or is_pharma or is_data_exch)
        else (2.8 if is_hardware_ems else 3.5)
    )
    fair_pb = max(0.8, min(2.6 * sector_factor, max_pb))
    if book_val > 0:
        models.append(book_val * fair_pb)

    # 7.-12. 6 DCF-Modelle (5J & 10J mit Growth-, EBITDA- und Revenue-Exit)
    if fcf_per_share > 0 and not is_shipping:
        wacc = (
            0.082
            if (growth_tech or is_luxury or is_data_exch)
            else (
                0.095
                if is_pharma
                else (0.105 if (sector_factor < 0.78 or is_oil_gas) else 0.092)
            )
        )
        g_stage1 = max(
            0.05 if is_precious_metal else 0.02,
            min(
                wachstum_pct / 100.0,
                0.16
                if (growth_tech or is_luxury or is_data_exch)
                else (
                    0.08
                    if is_pharma
                    else (0.05 if is_oil_gas else (0.08 if is_hardware_ems else 0.10))
                ),
            ),
        )
        g_terminal = (
            0.03
            if (growth_tech or is_luxury or is_data_exch)
            else 0.02
        )

        def project_fcf(years: int):
            pv = 0.0
            cf = fcf_per_share
            for yr in range(1, years + 1):
                yr_g = g_stage1 if yr <= 5 else (g_stage1 + g_terminal) / 2.0
                cf *= 1.0 + yr_g
                pv += cf / ((1.0 + wacc) ** yr)
            return pv, cf

        pv5, cf5 = project_fcf(5)
        pv10, cf10 = project_fcf(10)

        tv5_tg = (cf5 * (1.0 + g_terminal)) / max(0.035, wacc - g_terminal)
        models.append(pv5 + tv5_tg / ((1.0 + wacc) ** 5))

        tv10_tg = (cf10 * (1.0 + g_terminal)) / max(0.035, wacc - g_terminal)
        models.append(pv10 + tv10_tg / ((1.0 + wacc) ** 10))

        if ebitda > 0 and shares > 0:
            ebitda_ps = ebitda / shares
            net_cash_ps = net_cash / shares
            ebitda_5 = ebitda_ps * ((1.0 + g_stage1) ** 5)
            tv5_eb = max(0.0, (ebitda_5 * fair_ev_ebitda) + net_cash_ps)
            models.append(pv5 + tv5_eb / ((1.0 + wacc) ** 5))

            g_mid = (g_stage1 + g_terminal) / 2.0
            ebitda_10 = ebitda_5 * ((1.0 + g_mid) ** 5)
            tv10_eb = max(0.0, (ebitda_10 * fair_ev_ebitda) + net_cash_ps)
            models.append(pv10 + tv10_eb / ((1.0 + wacc) ** 10))

        if rev_per_share > 0:
            net_cash_ps = net_cash / shares if shares > 0 else 0.0
            rev_5 = rev_per_share * ((1.0 + g_stage1) ** 5)
            tv5_rev = max(0.0, (rev_5 * fair_ev_rev) + net_cash_ps)
            models.append(pv5 + tv5_rev / ((1.0 + wacc) ** 5))

            g_mid = (g_stage1 + g_terminal) / 2.0
            rev_10 = rev_5 * ((1.0 + g_mid) ** 5)
            tv10_rev = max(0.0, (rev_10 * fair_ev_rev) + net_cash_ps)
            models.append(pv10 + tv10_rev / ((1.0 + wacc) ** 10))

    lower_mult = (
        0.80
        if is_shipping
        else (0.55 if is_net else (0.65 if ("abbn" in combined or is_snow) else 0.50))
    )
    upper_mult = (
        2.25
        if (growth_tech or is_luxury)
        else (
            1.50
            if is_data_exch
            else (
                1.30
                if is_utility
                else (
                    1.20
                    if is_reit
                    else (
                        1.35
                        if is_pharma
                        else (
                            1.25
                            if is_steel_mining
                            else (
                                1.30
                                if is_oil_gas
                                else (1.85 if is_medtech_rmd else 1.65)
                            )
                        )
                    )
                )
            )
        )
    )
    valid_models = [
        m for m in models if (preis * lower_mult) <= m <= (preis * upper_mult)
    ]

    if not valid_models:
        if models:
            median_m = statistics.median(models)
            return max(preis * lower_mult, min(median_m, preis * upper_mult))
        return preis

    inv_fv = statistics.mean(valid_models)
    return max(preis * lower_mult, min(inv_fv, preis * upper_mult))


def _insert_cache_with_fallback(chunk: list):
    """Schreibt Daten in fair_value_cache und lässt optionale Spalten weg, falls in DB noch nicht angelegt."""
    optional_cols = {"waehrung", "unterkategorie"}
    try:
        supabase.table("fair_value_cache").insert(chunk).execute()
        return
    except Exception:
        pass

    current = [dict(item) for item in chunk]
    for col in optional_cols:
        for row in current:
            row.pop(col, None)
        try:
            supabase.table("fair_value_cache").insert(current).execute()
            return
        except Exception:
            continue

    supabase.table("fair_value_cache").insert(current).execute()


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
        existing_subcat = str(
            row.get("unterkategorie") or row.get("sub_kategorie") or ""
        ).strip()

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
            info.setdefault("symbol", ticker_clean)

            trade_curr = str(info.get("currency") or "EUR").strip().upper()
            fin_curr = (
                str(info.get("financialCurrency") or trade_curr)
                .strip()
                .upper()
            )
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

            if not is_bank_or_financial(sektor, info) and not is_insurance(
                sektor, info
            ):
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
                                cf_stmt.loc["Capital Expenditure"].iloc[0],
                                0.0,
                            )
                            if "Capital Expenditure" in cf_stmt.index
                            else 0.0
                        )
                        if shares_out > 0:
                            fcf_from_stmt = (
                                (op_cf - capex) / shares_out
                            ) * fx_rate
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

        unterkategorie = existing_subcat or infer_subcategory(info, sektor)
        if not existing_subcat and unterkategorie:
            try:
                supabase.table("watchlist").update(
                    {"unterkategorie": unterkategorie}
                ).eq("ticker", ticker_clean).execute()
            except Exception:
                pass

        bank_mode = is_bank_or_financial(sektor, info)
        growth_tech = is_growth_tech(sektor, info)
        sec_factor = get_sector_factor(sektor, info)

        max_growth_pct = 18.0 if growth_tech else 12.0
        wachstum = max(0.0, min(raw_growth * 100, max_growth_pct))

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
            "unterkategorie": str(unterkategorie),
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
        check_tickers = {
            "AAP",
            "MUV2.DE",
            "BX",
            "CIEN",
            "ANET",
            "VICR",
            "RWE.DE",
            "LYV",
            "LUV",
            "FISV",
            "AMKR",
            "CVS",
            "WKL.AS",
            "AIR.PA",
            "WM",
            "AMZN",
            "HLT",
            "TPR",
            "ABT",
            "GILD",
            "DLR",
            "COP",
            "NUE",
            "NET",
            "CMCSA",
        }
        for sample in processed_results:
            if sample["ticker"] in check_tickers:
                print("Check:", sample)

    if processed_results:
        try:
            supabase.table("fair_value_cache").delete().neq(
                "ticker", "DUMMY"
            ).execute()

            chunk_size = 500
            for i in range(0, len(processed_results), chunk_size):
                chunk = processed_results[i : i + chunk_size]
                _insert_cache_with_fallback(chunk)

            print(
                f"✅ Fritz hat {len(processed_results)} Titel neu kalibriert & in Supabase gespeichert!"
            )
        except Exception as e:
            print(f"❌ Fehler beim Speichern durch Fritz in Supabase: {e}")
    else:
        print("⚠️ Keine berechneten Ergebnisse zum Speichern vorhanden.")


if __name__ == "__main__":
    fritz_run_daily_prep()