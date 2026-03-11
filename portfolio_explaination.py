"""
portfolio_explanation.py
========================
Assignment FF26A1 - AI-Based Portfolio Explanation Engine

Uses the Anthropic Claude API to generate a structured explanation for a
selected (constrained) portfolio strategy and year, covering:
  * Sector concentration observations
  * MCap distribution observations
  * Brief portfolio risk commentary

The LLM is strictly instructed NOT to infer missing data or invent numbers.
All analysis is grounded only in the data explicitly passed to it.

Usage
-----
    # Interactive mode (recommended) - select strategy and year from a menu:
    python portfolio_explanation.py

    # Non-interactive - pass strategy and year directly:
    python portfolio_explanation.py strategy_1_constrained 2021

    API key must be set via environment variable:
        export ANTHROPIC_API_KEY="sk-ant-..."
"""

from __future__ import annotations

import ast
import csv
import math
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Optional

try:
    import anthropic
except ImportError:
    print("ERROR: 'anthropic' package not found.\n"
          "Install it with:  pip install anthropic")
    sys.exit(1)

# -----------------------------------------------------------------------------
# Configuration
# -----------------------------------------------------------------------------

# API key loaded from environment variable - do NOT hardcode secrets here
API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")

# Input files - output.csv is the CONSTRAINED portfolio produced by Step 2
CONSTRAINED_PATH = "output.csv"
MCAP_PATH        = "assignment_mcap.csv"
SECTOR_PATH      = "assignment_sector_data.csv"

MODEL      = "claude-sonnet-4-5"
MAX_TOKENS = 1500

DIVIDER = "=" * 60


# -----------------------------------------------------------------------------
# Utility helpers
# -----------------------------------------------------------------------------

def _abort(message: str) -> None:
    """Print an error message and exit with a non-zero status."""
    print(f"\nERROR: {message}")
    sys.exit(1)


def _parse_stock_list(raw: str) -> list[str]:
    """Parse a stringified Python list of stock names into a Python list."""
    raw = raw.strip()
    if not raw or raw.lower() in ("nan", "none", "[]", ""):
        return []
    try:
        result = ast.literal_eval(raw)
        if isinstance(result, list):
            return [str(s).strip() for s in result if str(s).strip()]
        return []
    except (ValueError, SyntaxError):
        # Fallback: comma-separated string stripped of brackets / stray quotes
        return [
            s.strip().strip("'\"")
            for s in raw.strip("[]").split(",")
            if s.strip().strip("'\"")
        ]


def _percentile(values: list[float], pct: float) -> float:
    """
    Nearest-rank percentile (1-based). pct is in [0, 100].
    Assumes *values* is already sorted ascending.
    """
    if not values:
        raise ValueError("Cannot compute percentile of an empty list.")
    rank = math.ceil(pct / 100.0 * len(values))
    idx  = max(0, min(rank - 1, len(values) - 1))
    return values[idx]


# -----------------------------------------------------------------------------
# Interactive menu
# -----------------------------------------------------------------------------

def _select_from_menu(prompt: str, options: list[str]) -> str:
    """
    Display a numbered menu and return the user's chosen option.
    Re-prompts on invalid input. Uses ASCII hyphen for Windows compatibility.
    """
    print(f"\n{prompt}")
    for i, opt in enumerate(options, 1):
        print(f"  [{i}] {opt}")
    while True:
        raw = input(f"\nEnter number (1-{len(options)}): ").strip()
        if raw.isdigit():
            idx = int(raw) - 1
            if 0 <= idx < len(options):
                return options[idx]
        print(f"  Invalid choice - please enter a number between 1 and {len(options)}.")


# -----------------------------------------------------------------------------
# Data loaders
# -----------------------------------------------------------------------------

def get_available_strategies_and_years(path: str) -> tuple[list[str], list[str]]:
    """
    Scan output.csv and return:
      strategies - sorted, deduplicated list of strategy names in the file
      years      - sorted list of 4-digit year column headers
    """
    csv_path = Path(path)
    if not csv_path.is_file():
        _abort(f"Constrained portfolio file not found: '{path}'\n"
               "       Run portfolio_constraint.py first to generate it.")

    with open(csv_path, newline="", encoding="utf-8") as f:
        reader  = csv.DictReader(f)
        headers = list(reader.fieldnames or [])
        years   = sorted(h for h in headers if h.isdigit() and len(h) == 4)

        # Deduplicate while preserving insertion order, then sort
        seen: set[str] = set()
        strategies: list[str] = []
        for row in reader:
            name = row.get("strat_name", "").strip()
            if name and name not in seen:
                strategies.append(name)
                seen.add(name)

    return sorted(strategies), years


def load_portfolio_stocks(path: str, strat_name: str, year: str) -> Optional[list[str]]:
    """
    Return the stock list for (strat_name, year) from the constrained CSV.
    Accepts both the exact name and the name with '_constrained' appended.
    Returns None if the strategy row is not found.
    """
    csv_path = Path(path)
    if not csv_path.is_file():
        _abort(f"Constrained portfolio file not found: '{path}'\n"
               "       Run portfolio_constraint.py first to generate it.")

    accepted = {strat_name, f"{strat_name}_constrained"}

    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("strat_name", "").strip() in accepted:
                return _parse_stock_list(row.get(year, "[]"))

    return None


def load_mcap_for_stocks(
    path: str, stocks: list[str], year: str
) -> tuple[dict[str, Optional[float]], Optional[float]]:
    """
    Returns:
      stock_mcap - {stock: float | None}  (None = data absent for that stock)
      cutoff     - 80th-percentile MCap across the full universe for *year*
    """
    csv_path = Path(path)
    if not csv_path.is_file():
        _abort(f"MCap file not found: '{path}'")

    with open(csv_path, newline="", encoding="utf-8") as f:
        headers = list(csv.DictReader(f).fieldnames or [])

    if not headers:
        _abort(f"MCap file '{path}' has no headers.")

    # Resolve year column: exact match first, then substring
    yr_col: Optional[str] = year if year in headers else next(
        (h for h in headers if year in h), None
    )
    if yr_col is None:
        print(f"WARNING: Year '{year}' not found in '{path}' - MCap unavailable.")

    co_col    = headers[0]
    stock_set = set(stocks)
    stock_mcap: dict[str, Optional[float]] = {s: None for s in stocks}
    universe_vals: list[float] = []

    with open(csv_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            name = str(row.get(co_col, "")).strip()
            if not name:
                continue
            raw_val = row.get(yr_col, "") if yr_col else ""
            try:
                val = float(str(raw_val).replace(",", "").strip())
                if val > 0:
                    universe_vals.append(val)
                    if name in stock_set:
                        stock_mcap[name] = val
            except (ValueError, TypeError):
                pass

    cutoff: Optional[float] = (
        _percentile(sorted(universe_vals), 80) if universe_vals else None
    )
    return stock_mcap, cutoff


def load_sectors(path: str, stocks: list[str]) -> dict[str, str]:
    """Return {stock: sector} for each stock; 'Unknown' when data is absent."""
    csv_path = Path(path)
    if not csv_path.is_file():
        _abort(f"Sector file not found: '{path}'")

    result: dict[str, str] = {s: "Unknown" for s in stocks}

    with open(csv_path, newline="", encoding="utf-8") as f:
        reader  = csv.DictReader(f)
        headers = list(reader.fieldnames or [])

        # Find CO_NAME column (handle variations)
        co_col = next((h for h in headers if "CO_NAME" in h), headers[0] if headers else None)
        
        # Find Sector column (handle variations like "[Sector" with brackets)
        sec_col = next((h for h in headers if "Sector" in h), None)
        
        if not co_col or not sec_col:
            _abort(
                f"Required columns not found in '{path}'.\n"
                f"  Looking for: 'CO_NAME' and 'Sector' (or variants).\n"
                f"  Found: {headers}"
            )

        for row in reader:
            name = str(row.get(co_col, "")).strip()
            if name in result:
                sec = str(row.get(sec_col, "")).strip()
                result[name] = sec if sec and sec.lower() not in ("nan", "") else "Unknown"

    return result


# -----------------------------------------------------------------------------
# Prompt construction
# -----------------------------------------------------------------------------

SYSTEM_PROMPT = """\
You are a quantitative portfolio analyst assistant.

Your task is to provide a structured, factual explanation of a portfolio's
characteristics for a given year, based SOLELY on the data provided below.

STRICT RULES - violating any of these is unacceptable:
1. Do NOT infer, estimate, or invent any numbers not explicitly present in the data.
2. If MCap data is missing for a stock, state it is missing - do not guess a value.
3. If sector data is missing, refer to the stock as belonging to "Unknown" sector.
4. Do not reference any external knowledge about the companies or their performance.
5. Base every observation exclusively on the figures provided in the user message.

RESPONSE FORMAT - always include all three sections:

## 1. Sector Concentration Analysis
- List each sector, its stock count, and its percentage of the total portfolio.
- Identify the most concentrated sector and comment relative to the 25% cap.

## 2. MCap Distribution Analysis
- Summarise the MCap values (highest, lowest, approximate median).
- Explicitly flag any stocks with missing MCap data.
- Note the universe-level 80th-percentile cutoff if provided.

## 3. Portfolio Risk Commentary
- Provide a brief (3-5 sentences) risk assessment based strictly on the sector
  and MCap data provided. Do not introduce external market context.
"""


def build_user_prompt(
    strat_name: str,
    year: str,
    stocks: list[str],
    mcap_data: dict[str, Optional[float]],
    sector_data: dict[str, str],
    mcap_cutoff: Optional[float],
) -> str:
    n = len(stocks)

    sector_counts = Counter(sector_data[s] for s in stocks)
    sector_lines  = "\n".join(
        f"  {sec}: {cnt} stock(s)  ({cnt / n * 100:.1f}% of portfolio)"
        for sec, cnt in sorted(sector_counts.items(), key=lambda x: -x[1])
    )

    mcap_lines = "\n".join(
        f"  {s}: {mcap_data[s]:.2f}" if mcap_data.get(s) is not None
        else f"  {s}: MCap data MISSING"
        for s in stocks
    )

    cutoff_line = (
        f"Universe 80th-percentile MCap cutoff for {year}: {mcap_cutoff:.2f}"
        if mcap_cutoff is not None
        else f"Universe MCap cutoff for {year}: NOT AVAILABLE"
    )

    stock_block  = "\n".join(f"  {s}" for s in stocks)

    return (
        f'Please explain the "{strat_name}" portfolio\'s sector concentration '
        f"and MCap profile for {year}.\n\n"
        f"=== PORTFOLIO DATA (source: output.csv + assignment CSVs) ===\n"
        f"Strategy      : {strat_name}\n"
        f"Year          : {year}\n"
        f"Portfolio size: {n} stock(s)\n\n"
        f"--- Stock list ---\n{stock_block}\n\n"
        f"--- Sector breakdown ---\n{sector_lines or '  (no stocks)'}\n\n"
        f"--- MCap values ---\n{mcap_lines or '  (no stocks)'}\n\n"
        f"--- MCap universe reference ---\n{cutoff_line}\n\n"
        "Please provide:\n"
        "1. Sector concentration observation\n"
        "2. MCap distribution observation\n"
        "3. Brief portfolio risk commentary\n\n"
        "IMPORTANT: Use ONLY the numbers provided above. "
        "Do not infer or invent any data.\n"
    )


# -----------------------------------------------------------------------------
# API call
# -----------------------------------------------------------------------------

def call_claude(user_prompt: str) -> tuple[str, int, int]:
    """
    Call the Claude API and return (reply_text, input_tokens, output_tokens).
    Exits with a clear message on any API error.
    """
    client = anthropic.Anthropic(api_key=API_KEY)
    print("Calling Claude API... (this may take a few seconds)\n")

    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_prompt}],
        )
    except anthropic.APIConnectionError as exc:
        _abort(f"Could not connect to Anthropic API.\n{exc}")
    except anthropic.AuthenticationError:
        _abort("Invalid API key. Check your ANTHROPIC_API_KEY environment variable.")
    except anthropic.RateLimitError:
        _abort("Rate limit reached. Wait a moment and retry.")
    except anthropic.APIStatusError as exc:
        _abort(f"API returned status {exc.status_code}.\n{exc.message}")

    reply = "".join(
        block.text for block in response.content if hasattr(block, "text")
    )
    return reply, response.usage.input_tokens, response.usage.output_tokens


# -----------------------------------------------------------------------------
# Output
# -----------------------------------------------------------------------------

def save_output(strat: str, year: str, user_prompt: str, reply: str) -> str:
    """Write the full session (prompts + response) to a .txt file."""
    out_path = f"explanation_{strat}_{year}.txt"
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(f"Strategy  : {strat}\n")
        f.write(f"Year      : {year}\n")
        f.write(f"Model     : {MODEL}\n")
        f.write(f"Source    : {CONSTRAINED_PATH}\n")
        f.write(f"\n{DIVIDER}\nSYSTEM PROMPT\n{DIVIDER}\n{SYSTEM_PROMPT}")
        f.write(f"\n{DIVIDER}\nUSER PROMPT\n{DIVIDER}\n{user_prompt}")
        f.write(f"\n{DIVIDER}\nCLAUDE'S RESPONSE\n{DIVIDER}\n{reply}\n")
    return out_path


# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------

def main() -> None:
    print(f"\n{DIVIDER}")
    print("Portfolio Explanation Engine  |  Assignment FF26A1")
    print(DIVIDER)

    # Check API key early so the user is not prompted for selections only to
    # hit an auth error afterwards.
    if not API_KEY:
        _abort(
            "Anthropic API key not set.\n"
            "Export it with:  export ANTHROPIC_API_KEY='sk-ant-...'"
        )

    # ------------------------------------------------------------------
    # Resolve strategy & year
    # ------------------------------------------------------------------
    if len(sys.argv) == 3:
        # Non-interactive: validate supplied values against the CSV
        strat = sys.argv[1]
        year  = sys.argv[2]

        strategies, years = get_available_strategies_and_years(CONSTRAINED_PATH)

        if strat not in strategies:
            _abort(
                f"Strategy '{strat}' not found in '{CONSTRAINED_PATH}'.\n"
                f"  Available: {', '.join(strategies)}"
            )
        if year not in years:
            _abort(
                f"Year '{year}' not found in '{CONSTRAINED_PATH}'.\n"
                f"  Available: {', '.join(years)}"
            )

        print(f"Strategy  : {strat}  (from command line)")
        print(f"Year      : {year}  (from command line)")

    elif len(sys.argv) == 1:
        # Interactive: load options from the CSV and present menus
        strategies, years = get_available_strategies_and_years(CONSTRAINED_PATH)

        if not strategies:
            _abort(f"No strategies found in '{CONSTRAINED_PATH}'.")
        if not years:
            _abort(f"No year columns (4-digit) found in '{CONSTRAINED_PATH}'.")

        strat = _select_from_menu("Select a strategy:", strategies)
        year  = _select_from_menu("Select a year:", years)

        print(f"\nStrategy  : {strat}")
        print(f"Year      : {year}")

    else:
        print("Usage: python portfolio_explanation.py [strategy_name year]")
        sys.exit(1)

    print(f"Source    : {CONSTRAINED_PATH}  (constrained portfolio)")
    print(DIVIDER)

    # ------------------------------------------------------------------
    # Load data
    # ------------------------------------------------------------------
    print()
    stocks = load_portfolio_stocks(CONSTRAINED_PATH, strat, year)
    if stocks is None:
        _abort(f"Strategy '{strat}' not found in '{CONSTRAINED_PATH}'.")
    if not stocks:
        print(f"INFO: No stocks found for '{strat}' / {year}. Nothing to explain.")
        sys.exit(0)

    print(f"Loaded {len(stocks)} stock(s) for {strat} / {year}.")

    mcap_data, mcap_cutoff = load_mcap_for_stocks(MCAP_PATH, stocks, year)
    sector_data             = load_sectors(SECTOR_PATH, stocks)

    missing_mcap   = [s for s, v in mcap_data.items()   if v is None]
    missing_sector = [s for s, v in sector_data.items() if v == "Unknown"]
    if missing_mcap:
        print(f"WARNING: MCap data missing for {len(missing_mcap)} "
              f"stock(s): {', '.join(missing_mcap)}")
    if missing_sector:
        print(f"WARNING: Sector data missing for {len(missing_sector)} "
              f"stock(s): {', '.join(missing_sector)}")

    # ------------------------------------------------------------------
    # Build prompt, call API, display & save
    # ------------------------------------------------------------------
    user_prompt = build_user_prompt(strat, year, stocks, mcap_data, sector_data, mcap_cutoff)

    print("\n--- USER PROMPT (sent to Claude) ---")
    print(user_prompt)
    print("--- END OF USER PROMPT ---\n")

    reply, in_tok, out_tok = call_claude(user_prompt)

    print(DIVIDER)
    print("CLAUDE'S EXPLANATION")
    print(DIVIDER)
    print(reply)
    print(DIVIDER)
    print(f"\nTokens used - input: {in_tok}  output: {out_tok}")

    out_path = save_output(strat, year, user_prompt, reply)
    print(f"\nFull session saved -> {out_path}")


if __name__ == "__main__":
    main()