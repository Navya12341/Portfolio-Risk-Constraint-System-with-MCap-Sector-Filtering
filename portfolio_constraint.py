"""
portfolio_constraint.py
=======================
Assignment FF26A1 – Portfolio Constraint Engine

Applies two portfolio-level constraints to every investment-rule strategy,
year by year:

  1. MCap Filtering   – remove stocks in the bottom 20% of the full yearly
                        MCap universe; also remove stocks with missing MCap.
  2. Sector Exposure  – no single sector may exceed floor(25% × n) stocks,
                        where n is the current portfolio size (recalculated
                        after every removal).

Design Principles
-----------------
  • All constraints are deterministic and stable
  • Logging at two levels: INFO (high-level overview), DEBUG (stock-by-stock removal)
  • Type hints throughout for better IDE support and documentation
  • Comprehensive docstrings with parameter descriptions

Usage
-----
    python portfolio_constraint.py

Inputs  (same directory or configured via constants below):
    assignment_investment_rules.csv
    assignment_mcap.csv
    assignment_sector_data.csv

Outputs:
    output.csv          – constrained portfolios, same structure as input
    constraint_log.txt  – per-stock removal records (DEBUG-level detail)
    summary.csv         – before/after stock counts per strategy × year

Exit Codes:
    0 – successful completion
    1 – missing input files or processing error
"""

from __future__ import annotations

import ast
import csv
import logging
import math
import sys
import traceback
from pathlib import Path
from typing import Optional

import pandas as pd

# ─────────────────────────────────────────────────────────────────────────────
# Configuration
# ─────────────────────────────────────────────────────────────────────────────

RULES_PATH   = "assignment_investment_rules.csv"
MCAP_PATH    = "assignment_mcap.csv"
SECTOR_PATH  = "assignment_sector_data.csv"
OUTPUT_PATH  = "output.csv"
LOG_PATH     = "constraint_log.txt"
SUMMARY_PATH = "summary.csv"

STRAT_COL      = "strat_name"
MCAP_KEEP_PCT  = 0.80    # retain top 80% → drop bottom 20%
SECTOR_MAX_PCT = 0.25    # max fraction for any single sector


# ─────────────────────────────────────────────────────────────────────────────
# Logging – console (INFO) + file (DEBUG)
# ─────────────────────────────────────────────────────────────────────────────

def _setup_logging() -> logging.Logger:
    log = logging.getLogger("FF26A1")
    log.setLevel(logging.DEBUG)
    fmt = logging.Formatter("%(asctime)s [%(levelname)-5s] %(message)s",
                            datefmt="%H:%M:%S")

    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)

    fh = logging.FileHandler(LOG_PATH, mode="w", encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)

    log.addHandler(ch)
    log.addHandler(fh)
    return log


log = _setup_logging()


# ─────────────────────────────────────────────────────────────────────────────
# Data loading
# ─────────────────────────────────────────────────────────────────────────────

def _parse_stock_list(raw: any) -> list[str]:
    """
    Safely convert any cell value to a Python list of stock-name strings.
    
    Handles multiple formats:
      • None / NaN / "" → []
      • Already a list → deduplicated and stripped
      • String representation of list "[...]" → parsed via ast.literal_eval
      • Comma-separated string → split and cleaned
    
    Args:
        raw: Cell value from DataFrame (any type)
    
    Returns:
        List of non-empty trimmed stock name strings
    """
    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(s).strip() for s in raw if str(s).strip()]
    
    raw_str = str(raw).strip()
    if not raw_str or raw_str.lower() in ("nan", "none", "[]", ""):
        return []
    
    # Try parsing as Python literal (e.g., "['HDFC Bank', 'TCS']")
    try:
        result = ast.literal_eval(raw_str)
        if isinstance(result, list):
            return [str(s).strip() for s in result if str(s).strip()]
        return []
    except (ValueError, SyntaxError):
        # Fallback: treat as comma-separated string
        return [s.strip().strip("'\"")
                for s in raw_str.strip("[]").split(",")
                if s.strip().strip("'\"")]


def load_rules(path: str) -> pd.DataFrame:
    """
    Load investment strategy rules from CSV.
    
    First column is strategy name; remaining columns are years with stock lists.
    Stock lists are parsed from string representations to Python lists.
    
    Args:
        path: Path to rules CSV file
    
    Returns:
        DataFrame with strategies and their portfolios per year
    
    Raises:
        FileNotFoundError: If file doesn't exist
        pd.errors.EmptyDataError: If CSV is empty
        Exception: For other CSV parsing issues
    """
    if not Path(path).exists():
        raise FileNotFoundError(f"Rules file not found: {path}")
    
    try:
        df = pd.read_csv(path, dtype=str)
    except pd.errors.EmptyDataError:
        raise pd.errors.EmptyDataError(f"Rules file is empty: {path}")
    except Exception as e:
        raise Exception(f"Failed to parse rules CSV '{path}': {e}") from e
    
    if df.empty:
        raise ValueError(f"Rules CSV contains no data: {path}")
    
    df.fillna("[]", inplace=True)
    year_cols = [c for c in df.columns if c != STRAT_COL]
    
    for col in year_cols:
        df[col] = df[col].apply(_parse_stock_list)
    
    log.info(f"Rules   : {len(df)} strategies × {len(year_cols)} years  ({path})")
    return df


def load_mcap(path: str) -> dict[str, dict[str, float]]:
    """
    Load market cap data from CSV.
    
    Format: first column is company name, remaining columns are years with MCap values.
    Non-positive and unparseable values are silently ignored.
    
    Args:
        path: Path to MCap CSV file
    
    Returns:
        Nested dict: {year_str: {company_name: float_mcap, ...}, ...}
    
    Raises:
        FileNotFoundError: If file doesn't exist
        pd.errors.EmptyDataError: If CSV is empty
    """
    if not Path(path).exists():
        raise FileNotFoundError(f"MCap file not found: {path}")
    
    try:
        df = pd.read_csv(path, dtype=str)
    except pd.errors.EmptyDataError:
        raise pd.errors.EmptyDataError(f"MCap file is empty: {path}")
    except Exception as e:
        raise Exception(f"Failed to parse MCap CSV '{path}': {e}") from e
    
    co_col    = df.columns[0]
    year_cols = [c for c in df.columns if c != co_col]

    mcap: dict[str, dict[str, float]] = {}
    for yr in year_cols:
        yr_dict: dict[str, float] = {}
        for _, row in df.iterrows():
            name = str(row[co_col]).strip()
            if not name or name.lower() in ("nan", ""):
                continue
            try:
                val = float(str(row[yr]).replace(",", "").strip())
                if val > 0:
                    yr_dict[name] = val
            except (ValueError, TypeError):
                # Skip companies with missing/invalid MCap for this year
                pass
        mcap[yr] = yr_dict

    first_yr = year_cols[0] if year_cols else "N/A"
    log.info(f"MCap    : {len(year_cols)} years  "
             f"(companies in {first_yr}: {len(mcap.get(first_yr, {}))})  ({path})")
    return mcap


def load_sector(path: str) -> dict[str, str]:
    """
    Load company-sector mappings from CSV.
    
    Format: first column is company name, second column is sector name.
    Missing sectors are mapped to 'Unknown'.
    
    Args:
        path: Path to sector CSV file
    
    Returns:
        Dict mapping {company_name: sector_name, ...}
    
    Raises:
        FileNotFoundError: If file doesn't exist
        pd.errors.EmptyDataError: If CSV is empty
        IndexError: If CSV has fewer than 2 columns
    """
    if not Path(path).exists():
        raise FileNotFoundError(f"Sector file not found: {path}")
    
    try:
        df = pd.read_csv(path, dtype=str)
    except pd.errors.EmptyDataError:
        raise pd.errors.EmptyDataError(f"Sector file is empty: {path}")
    except Exception as e:
        raise Exception(f"Failed to parse sector CSV '{path}': {e}") from e
    
    if len(df.columns) < 2:
        raise ValueError(f"Sector CSV must have at least 2 columns, got {len(df.columns)}")
    
    co_col  = df.columns[0]
    sec_col = df.columns[1]

    sector_map: dict[str, str] = {}
    for _, row in df.iterrows():
        name   = str(row[co_col]).strip()
        if not name or name.lower() in ("nan", ""):
            continue
        sector = str(row[sec_col]).strip() if pd.notna(row[sec_col]) else ""
        sector_map[name] = (
            sector if sector and sector.lower() not in ("nan", "") else "Unknown"
        )

    log.info(f"Sector  : {len(sector_map)} companies mapped  ({path})")
    return sector_map


# ─────────────────────────────────────────────────────────────────────────────
# Step 2.1 – MCap filtering
# ─────────────────────────────────────────────────────────────────────────────

def _mcap_cutoff(year: str,
                 mcap: dict[str, dict[str, float]]) -> tuple[Optional[float], int]:
    """
    Calculate the 80th-percentile MCap cutoff for a given year.
    
    Stocks below this cutoff (in the bottom 20% of the universe) will be removed.
    Uses ceiling-based ranking to be conservative (keep at least 80% of universe).
    
    Args:
        year: Year string to look up in mcap dict
        mcap: Nested dict {year: {company: mcap_value, ...}, ...}
    
    Returns:
        Tuple of (cutoff_value, universe_size):
          • cutoff_value: MCap threshold (float), or None if no data for year
          • universe_size: Total companies with data for year
    """
    yr_dict = mcap.get(year, {})
    if not yr_dict:
        return None, 0
    vals        = sorted(yr_dict.values(), reverse=True)
    N           = len(vals)
    cutoff_rank = math.ceil(MCAP_KEEP_PCT * N)   # 1-based rank of boundary
    return float(vals[cutoff_rank - 1]), N


def apply_mcap_filter(stocks: list[str], year: str,
                      mcap: dict[str, dict[str, float]],
                      tag: str) -> list[str]:
    """
    Remove stocks below the 80th-percentile MCap cutoff or with missing data.
    
    Stocks are removed if:
      1. MCap data is missing for this year
      2. MCap value is below the year's 80th-percentile cutoff
    
    Args:
        stocks: Portfolio stocks before filter
        year: Year string for MCap lookup
        mcap: Nested MCap dict {year: {company: value, ...}, ...}
        tag: Log tag for identifying this portfolio (e.g., "[strategy|2022]")
    
    Returns:
        Filtered list with only stocks passing the MCap threshold
    """
    cutoff, universe_n = _mcap_cutoff(year, mcap)
    yr_dict = mcap.get(year, {})
    kept: list[str] = []

    for stock in stocks:
        val = yr_dict.get(stock)
        if val is None:
            log.debug(f"  {tag} MCAP-REMOVE '{stock}'  reason=NO_DATA")
        elif cutoff is not None and val < cutoff:
            log.debug(f"  {tag} MCAP-REMOVE '{stock}'  "
                      f"mcap={val:.2f}  cutoff={cutoff:.2f}  universe_n={universe_n}")
        else:
            kept.append(stock)

    removed = len(stocks) - len(kept)
    if removed:
        log.info(f"  {tag} MCap filter: −{removed} removed  kept={len(kept)}")
    return kept


# ─────────────────────────────────────────────────────────────────────────────
# Step 2.2 – Sector-exposure constraint
# ─────────────────────────────────────────────────────────────────────────────

def apply_sector_constraint(stocks: list[str], year: str,
                             mcap: dict[str, dict[str, float]],
                             sector_map: dict[str, str],
                             tag: str) -> list[str]:
    """
    Enforce per-sector cap: no sector may exceed floor(25% × n) stocks.
    
    When a sector exceeds its limit, the lowest-MCap stock is iteratively removed
    from the most over-limit sector. The limit is recalculated after each removal.
    
    Stocks with missing MCap are treated as MCap=0, so they're removed first.
    Stocks with 'Unknown' sector are treated like any other sector.
    
    Algorithm:
      1. Calculate limit = floor(25% × current_portfolio_size)
      2. Group stocks by sector
      3. If any sector exceeds limit, find the worst offender
      4. Remove the lowest-MCap stock from that sector
      5. Repeat until all sectors are within limit
    
    Args:
        stocks: Portfolio stocks before constraint
        year: Year string for MCap lookup
        mcap: Nested MCap dict {year: {company: value, ...}, ...}
        sector_map: Company-to-sector mapping dict
        tag: Log tag for identifying this portfolio (e.g., "[strategy|2022]")
    
    Returns:
        Filtered list with sector exposure constraints applied
    """
    yr_dict = mcap.get(year, {})
    current = list(stocks)
    removed = 0

    while True:
        n = len(current)
        if n == 0:
            break

        limit = math.floor(SECTOR_MAX_PCT * n)

        # Group stocks by sector
        groups: dict[str, list[str]] = {}
        for s in current:
            groups.setdefault(sector_map.get(s, "Unknown"), []).append(s)

        # Find violating sectors (exceeding limit)
        violating = {sec: stks for sec, stks in groups.items()
                     if len(stks) > limit}
        if not violating:
            break

        # Select worst offender: largest excess; alphabetical tiebreak for determinism
        cur_limit = limit
        worst_sec = max(violating,
                        key=lambda s: (len(violating[s]) - cur_limit, s))

        # Evict lowest-MCap stock from worst sector (missing MCap → 0)
        evict = min(violating[worst_sec], key=lambda s: yr_dict.get(s, 0.0))
        current.remove(evict)
        removed += 1

        log.debug(
            f"  {tag} SECTOR-REMOVE '{evict}'  sector='{worst_sec}'  "
            f"sector_count={len(violating[worst_sec])}  "
            f"limit={limit}  n_before={n}  "
            f"mcap={yr_dict.get(evict, 'N/A')}"
        )

    if removed:
        log.info(f"  {tag} Sector constraint: −{removed} removed  kept={len(current)}")
    return current


# ─────────────────────────────────────────────────────────────────────────────
# Pipeline
# ─────────────────────────────────────────────────────────────────────────────

def run_pipeline(
    rules: pd.DataFrame,
    mcap: dict[str, dict[str, float]],
    sector_map: dict[str, str],
) -> tuple[pd.DataFrame, list[dict]]:
    """
    Process every (strategy × year). Returns constrained DataFrame + summary records.
    Strategy names in output are suffixed with '_constrained'.
    """
    year_cols = [c for c in rules.columns if c != STRAT_COL]
    rows: list[dict]    = []
    summary: list[dict] = []
    total = len(rules)

    for i, (_, row) in enumerate(rules.iterrows(), 1):
        name    = str(row[STRAT_COL]).strip()
        out_row = {STRAT_COL: f"{name}_constrained"}
        log.info(f"[{i:>3}/{total}] Processing: {name}")

        for yr in year_cols:
            original: list[str] = row[yr]

            if not original:
                out_row[yr] = []
                summary.append({"strategy": name, "year": yr,
                                 "original": 0, "after_mcap": 0, "after_sector": 0,
                                 "mcap_removed": 0, "sector_removed": 0})
                continue

            tag          = f"[{name}|{yr}]"
            after_mcap   = apply_mcap_filter(original, yr, mcap, tag)
            after_sector = apply_sector_constraint(after_mcap, yr, mcap, sector_map, tag)
            out_row[yr]  = after_sector

            summary.append({
                "strategy":       name,
                "year":           yr,
                "original":       len(original),
                "after_mcap":     len(after_mcap),
                "after_sector":   len(after_sector),
                "mcap_removed":   len(original)   - len(after_mcap),
                "sector_removed": len(after_mcap) - len(after_sector),
            })

        rows.append(out_row)

    return pd.DataFrame(rows, columns=[STRAT_COL] + year_cols), summary


# ─────────────────────────────────────────────────────────────────────────────
# Output helpers
# ─────────────────────────────────────────────────────────────────────────────

def save_output(df: pd.DataFrame, path: str) -> None:
    """Write constrained portfolios as CSV with list columns as string literals."""
    out = df.copy()
    for col in out.columns:
        if col != STRAT_COL:
            out[col] = out[col].apply(lambda x: str(x) if isinstance(x, list) else "[]")
    out.to_csv(path, index=False)
    log.info(f"Output written  → {path}")


def save_summary(records: list[dict], path: str) -> None:
    """Write before/after stock counts per (strategy × year) to CSV."""
    active = [r for r in records if r["original"] > 0]
    if not active:
        log.warning("Summary: no active (strategy, year) combinations found.")
        return
    fieldnames = ["strategy", "year", "original",
                  "after_mcap", "after_sector", "mcap_removed", "sector_removed"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(active)
    log.info(f"Summary written → {path}  ({len(active)} rows)")


def print_summary_table(records: list[dict]) -> None:
    """Pretty-print before/after counts to the console."""
    active = [r for r in records if r["original"] > 0]
    if not active:
        return
    W = 72
    log.info("")
    log.info("─" * W)
    log.info(f"{'STRATEGY':<30} {'YEAR':<6} {'ORIG':>5} {'−MCAP':>6} {'−SECT':>6} {'FINAL':>6}")
    log.info("─" * W)
    for r in active:
        log.info(f"{r['strategy']:<30} {r['year']:<6} {r['original']:>5} "
                 f"{r['mcap_removed']:>6} {r['sector_removed']:>6} {r['after_sector']:>6}")
    log.info("─" * W)
    t_orig   = sum(r["original"]       for r in active)
    t_mcap   = sum(r["mcap_removed"]   for r in active)
    t_sect   = sum(r["sector_removed"] for r in active)
    t_final  = sum(r["after_sector"]   for r in active)
    log.info(f"{'TOTALS':<30} {'':6} {t_orig:>5} {t_mcap:>6} {t_sect:>6} {t_final:>6}")
    log.info("─" * W)
    log.info("")


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    """
    Main entry point for portfolio constraint engine.
    
    Orchestrates data loading, constraint pipeline, and output generation.
    
    Exit codes:
        0: Successful completion
        1: Input validation failure or processing error
    """
    log.info("=" * 60)
    log.info("Portfolio Constraint Engine  |  Assignment FF26A1")
    log.info("=" * 60)

    # Check for missing input files
    missing = [f for f in [RULES_PATH, MCAP_PATH, SECTOR_PATH]
               if not Path(f).is_file()]
    if missing:
        for f in missing:
            log.error(f"Input file not found: '{f}'")
        sys.exit(1)

    try:
        log.info("Loading input data...")
        rules      = load_rules(RULES_PATH)
        mcap       = load_mcap(MCAP_PATH)
        sector_map = load_sector(SECTOR_PATH)
        
        log.info("Running constraint pipeline...")
        result, summary = run_pipeline(rules, mcap, sector_map)

        log.info("Writing output files...")
        save_output(result, OUTPUT_PATH)
        save_summary(summary, SUMMARY_PATH)
        print_summary_table(summary)

        log.info("=" * 60)
        log.info(f"Done  →  output: {OUTPUT_PATH}   log: {LOG_PATH}   summary: {SUMMARY_PATH}")
        log.info("=" * 60)
        
    except FileNotFoundError as e:
        log.error(f"File not found: {e}")
        sys.exit(1)
    except (pd.errors.EmptyDataError, ValueError) as e:
        log.error(f"Data error: {e}")
        sys.exit(1)
    except Exception as e:
        log.error(f"Unexpected error: {e}")
        log.debug(traceback.format_exc())
        sys.exit(1)


if __name__ == "__main__":
    main()