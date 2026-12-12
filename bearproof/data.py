"""Market data with a same-day snapshot cache: compute is separated from the network,
so re-runs, tests and the dashboard never re-download what we already have."""
from __future__ import annotations

import hashlib
import io
import re
import sys
import time

import pandas as pd
import requests
import yfinance as yf

from .config import CACHE, DATA, now_pt

WIKI_SP500 = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"


def load_universe(extra: list[str] | None = None) -> pd.DataFrame:
    """S&P 500 constituents with GICS sector; refreshed weekly, falls back to cache."""
    cache = DATA / "sp500_universe.csv"
    df = None
    if cache.exists() and (time.time() - cache.stat().st_mtime) < 7 * 86400:
        df = pd.read_csv(cache)
    else:
        try:
            html = requests.get(WIKI_SP500, headers={"User-Agent": "Mozilla/5.0 (bearproof research)"}, timeout=20).text
            df = pd.read_html(io.StringIO(html))[0].rename(columns={
                "Symbol": "ticker", "Security": "name", "GICS Sector": "sector", "GICS Sub-Industry": "industry"})
            df = df[["ticker", "name", "sector", "industry"]]
            df["ticker"] = df["ticker"].str.replace(".", "-", regex=False)
            cache.parent.mkdir(parents=True, exist_ok=True)
            df.to_csv(cache, index=False)
        except Exception as exc:
            if not cache.exists():
                raise
            print(f"[warn] universe refresh failed ({exc}); using cache", file=sys.stderr)
            df = pd.read_csv(cache)
    for t in extra or []:
        t = t.upper()
        if t not in set(df.ticker):
            df = pd.concat([df, pd.DataFrame([{"ticker": t, "name": t, "sector": "Other", "industry": ""}])])
    return df.reset_index(drop=True)


def download(tickers: list[str], period: str, *, actions: bool = False, adjust: bool = True,
             interval: str = "1d", max_age_min: int = 60, prepost: bool = False) -> pd.DataFrame:
    """yf.download with a pickle snapshot keyed by (tickers, period, flags, PT date)."""
    key = hashlib.sha1(f"{sorted(tickers)}|{period}|{actions}|{adjust}|{interval}|{prepost}".encode()).hexdigest()[:16]
    path = CACHE / f"px_{now_pt():%Y%m%d}_{key}.pkl"
    if path.exists() and (time.time() - path.stat().st_mtime) < max_age_min * 60:
        return pd.read_pickle(path)
    df = yf.download(tickers, period=period, interval=interval, group_by="ticker", actions=actions,
                     auto_adjust=adjust, threads=True, progress=False, prepost=prepost)
    CACHE.mkdir(parents=True, exist_ok=True)
    df.to_pickle(path)
    for old in CACHE.glob("px_*.pkl"):  # keep 3 days of snapshots
        if time.time() - old.stat().st_mtime > 3 * 86400:
            old.unlink(missing_ok=True)
    return df


def frame(px: pd.DataFrame, ticker: str) -> pd.DataFrame | None:
    """One ticker's OHLCV out of a grouped download (works for 1 or many tickers)."""
    try:
        if isinstance(px.columns, pd.MultiIndex):
            if ticker not in px.columns.get_level_values(0):
                return None
            return px[ticker].dropna(subset=["Close"])
        return px.dropna(subset=["Close"])
    except KeyError:
        return None


_VERBS = r"\b(provides|operates|engages|designs|develops|manufactures|offers|owns|sells|produces|discovers|focuses|" \
         r"distributes|delivers|creates|researches|explores|acquires|invests|markets|retails|is a|is an|operates as)\b"


def about(summary: str | None, max_len: int = 95) -> str:
    """One plain line from a long business summary: 'Runs stock exchanges and clearing houses…'."""
    if not summary:
        return ""
    txt = re.sub(r"\b(Inc|Corp|Co|Ltd|Plc|N\.V|S\.A|L\.P|U\.S|No|St)\.", r"\1", summary.strip())
    first = re.split(r"(?<=[A-Za-z0-9\)])\.\s+(?=[A-Z])", txt, maxsplit=1)[0].rstrip(".")
    m = re.search(_VERBS, first)
    text = first[m.start():] if m else first
    text = re.split(r",? (in|across) (the United States|North America|the U\.S\.|over \d+|more than \d+|approximately)"
                    r"|,? worldwide|,? internationally|,? globally", text)[0]
    text = re.sub(r"^(self-administered and self-managed |a |an )", "", text, flags=re.I)
    text = re.sub(r"^is (a|an) ", "", text)
    text = re.sub(r"^engages in the provision of ", "provides ", text)
    text = re.sub(r"^engages in (the )?", "", text)
    text = re.sub(r"^operates as (a|an) ", "", text)
    if len(text) > max_len:
        cut = text[:max_len].rsplit(" ", 1)[0].rstrip(",;: ")
        text = re.sub(r",? (and|or|the|of|to|for|with)$", "", cut)
    return text[:1].upper() + text[1:]


def short_name(name: str | None) -> str:
    """'Verizon Communications Inc.' -> 'Verizon Communications'."""
    n = (name or "").strip()
    out = re.sub(r",?\s+(Inc|Incorporated|Corp|Corporation|Co|Company|Ltd|Limited|plc|PLC|N\.V|S\.A|Holdings?|Group, Inc)\.?$", "", n)
    if out.endswith(" and") or out.endswith(" &"):
        out = n  # "Eli Lilly and Company" stays whole
    return re.sub(r"^The ", "", out) or n


_BOILER = re.compile(r"^(in seeking|the fund|under normal|invests|the index|the investment|seeks to|the underlying)", re.I)


def etf_about(summary: str | None, category: str | None, name: str | None = None) -> str:
    """ETF prospectus text is boilerplate; say what the fund holds instead."""
    text = about(summary, 90)
    if text and not _BOILER.match(text):
        return text
    if category:
        return f"{category} ETF"
    return text or (name or "")
