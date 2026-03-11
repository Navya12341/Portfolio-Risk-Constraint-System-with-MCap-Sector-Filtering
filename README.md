# Portfolio Risk Constraint System with MCap & Sector Filtering

**Assignment:** FF26A1 – AI-Based Portfolio Strategy Constraint & Explanation Engine

## Overview

This project implements a production-grade portfolio constraint engine that applies two critical constraints to investment strategies:

1. **MCap Filtering** – Remove stocks in the bottom 20% of yearly market cap
2. **Sector Exposure Constraint** – Enforce a maximum of floor(25% × n) stocks per sector

The engine processes 100 investment strategies across 26 years (1997-2022), producing constrained portfolios alongside comprehensive audit logs and summary statistics.

---

## Project Structure

```
FidelFolio Project/
├── portfolio_constraint.py          # Main constraint engine
├── portfolio_explaination.py        # AI-powered portfolio explanation (requires Claude API)
├── assignment_investment_rules.csv  # Input: 100 strategies with yearly stock lists
├── assignment_mcap.csv              # Input: Market cap data (1990-2023)
├── assignment_sector_data.csv       # Input: Company-to-sector mappings
├── output.csv                       # Output: Constrained portfolios
├── summary.csv                      # Output: Before/after statistics per strategy×year
├── constraint_log.txt               # Output: Detailed removal audit trail
└── README.md                        # This file
```

---

## Quick Start

### Prerequisites

- Python 3.10+
- pandas
- Optional: anthropic (for portfolio explanation only)

### Installation

```bash
pip install pandas

# Optional (only for portfolio_explaination.py):
pip install anthropic
```

### Running the Constraint Engine

```bash
python3 portfolio_constraint.py
```

**Output:** Three files will be generated:
- `output.csv` – Constrained portfolios
- `summary.csv` – Before/after statistics
- `constraint_log.txt` – Detailed removal log

### Running Portfolio Explanation (Optional)

```bash
# Method 1: Use defaults (see portfolio_explaination.py constants)
export ANTHROPIC_API_KEY="sk-ant-..."
python3 portfolio_explaination.py

# Method 2: Pass strategy and year as arguments
python3 portfolio_explaination.py strategy_1_constrained 2021
```

---

## Constraint Details

### 1. MCap Filtering

**Algorithm:**
1. For each year, calculate the 80th percentile of the MCap universe
2. Remove all stocks below this threshold
3. Remove stocks with missing MCap data

**Example:**
- Universe size: 500 companies
- Cutoff rank: ceil(0.80 × 500) = 400
- Threshold: MCap value of 400th-ranked company
- Action: Remove stocks ranked 401–500 (bottom 20%)

### 2. Sector Exposure Constraint

**Algorithm:**
1. Calculate limit = floor(25% × current_portfolio_size)
2. For each sector, if count > limit, remove the lowest-MCap stock
3. Recalculate limit and repeat until all sectors are compliant

**Example:**
- Portfolio size before: 50 stocks
- Limit per sector: floor(0.25 × 50) = 12 stocks max per sector
- If Tech has 15 stocks → remove lowest-MCap Tech stock
- Repeat: new limit = floor(0.25 × 49) = 12
- Continue until all sectors ≤ 12

**Tiebreaker for Sector Selection:**
- If multiple sectors exceed the limit, choose the one with the largest excess
- Alphabetical order for deterministic results

---

## Output Files

### output.csv

Contains constrained portfolios. Format:
```
strat_name,1997,1998,1999,...,2022
strategy_1_constrained,"['HDFC Bank', 'TCS', 'Infosys']","['HDFC Bank', 'Reliance']",[],...
strategy_2_constrained,"['Hero Motocorp', 'M&M']","['Bajaj']",[],
...
```

- **strat_name:** Strategy name with "_constrained" suffix
- **Year columns:** Stock lists as Python list string representation
- **Empty portfolios:** Represented as `[]`

### summary.csv

Before/after statistics per strategy×year combination.

```
strategy,year,original,after_mcap,after_sector,mcap_removed,sector_removed
strategy_1,1997,50,45,43,5,2
strategy_1,1998,42,40,38,2,2
...
```

- **original:** Stocks before any constraint
- **after_mcap:** Stocks after MCap filter
- **after_sector:** Stocks after sector constraint (final)
- **mcap_removed:** Number of stocks removed by MCap filter
- **sector_removed:** Number of stocks removed by sector constraint

### constraint_log.txt

Detailed DEBUG-level removal log for audit trail and debugging.

```
20:35:40 [DEBUG]   [strategy_1|2015] MCAP-REMOVE 'Stock ABC'  reason=NO_DATA
20:35:40 [DEBUG]   [strategy_1|2015] MCAP-REMOVE 'Stock DEF'  mcap=250.00  cutoff=300.00  universe_n=500
20:35:41 [DEBUG]   [strategy_1|2015] SECTOR-REMOVE 'Stock GHI'  sector='Finance'  sector_count=14  limit=12  n_before=48  mcap=500.00
```

---

## Code Quality Improvements (v1.1)

### Enhanced Features

1. **Comprehensive Error Handling**
   - File existence checks with informative error messages
   - CSV parsing error handling with descriptive exceptions
   - Try-catch blocks in main with detailed error reporting

2. **Detailed Documentation**
   - Extended module docstring with design principles
   - Comprehensive docstrings for all functions (args, returns, raises)
   - Inline comments explaining complex logic

3. **Type Hints Throughout**
   - All function signatures include type annotations
   - Return types explicitly specified
   - Dict/list types fully parameterized (e.g., `dict[str, float]`)

4. **Better Error Messages**
   - User-facing INFO logs for major processing steps
   - DEBUG logs with detailed metadata for debugging
   - Exit codes: 0 (success), 1 (error)

5. **Code Organization**
   - Clear section headers for related functions
   - Logical grouping: data loading → filtering → output
   - Consistent naming conventions

### Code Structure

```
portfolio_constraint.py
├── Module docstring (overview + design principles)
├── Imports
├── Configuration constants
├── Logging setup
├── Data loading functions
│  ├── _parse_stock_list()
│  ├── load_rules()
│  ├── load_mcap()
│  └── load_sector()
├── MCap filtering
│  ├── _mcap_cutoff()
│  └── apply_mcap_filter()
├── Sector constraint
│  └── apply_sector_constraint()
├── Pipeline orchestration
│  └── run_pipeline()
├── Output helpers
│  ├── save_output()
│  ├── save_summary()
│  └── print_summary_table()
└── Entry point
   └── main()
```

---

## Example Usage

### Processing All Strategies

```bash
python3 portfolio_constraint.py
```

**Console Output:**
```
============================================================
Portfolio Constraint Engine  |  Assignment FF26A1
============================================================
Rules   : 100 strategies × 26 years  (assignment_investment_rules.csv)
MCap    : 34 years  (companies in 1990: 527)  (assignment_mcap.csv)
Sector  : 2500 companies mapped  (assignment_sector_data.csv)
Loading input data...
Running constraint pipeline...
[  1/100] Processing: strategy_1
  [strategy_1|1997] MCap filter: −5 removed  kept=45
  [strategy_1|1997] Sector constraint: −2 removed  kept=43
[  2/100] Processing: strategy_2
...
[100/100] Processing: strategy_100
Writing output files...
Output written  → output.csv
Summary written → summary.csv  (2303 rows)

─────────────────────────────────────────────────────────────
STRATEGY                       YEAR      ORIG −MCAP −SECT  FINAL
─────────────────────────────────────────────────────────────
strategy_1                     1997         50      5      2     43
strategy_1                     1998         42      2      2     38
...
─────────────────────────────────────────────────────────────
TOTALS                                  150163     56     14 150093
─────────────────────────────────────────────────────────────

Done  →  output: output.csv   log: constraint_log.txt   summary: summary.csv
============================================================
```

### Analyzing the Log

```bash
# Count removals by type
grep "MCAP-REMOVE" constraint_log.txt | wc -l
grep "SECTOR-REMOVE" constraint_log.txt | wc -l

# Find removals for a specific strategy
grep "\[strategy_5|" constraint_log.txt | head -20

# Analyze sector violations
grep "SECTOR-REMOVE" constraint_log.txt | grep "sector='Finance'" | wc -l
```

---

## Algorithm Walkthrough

### Example: Strategy S1, Year 2015

**Initial Portfolio:** 50 stocks
```
Original: [HDFC Bank, TCS, Infosys, Stock X, Stock Y, ...]
```

**Step 1: MCap Filter**
```
80th percentile cutoff: $300M
Remove: Stock X (MCap=$200M), Stock Y (no data)
After MCap: 48 stocks
```

**Step 2: Sector Constraint**
```
Limit = floor(0.25 × 48) = 12 stocks per sector

Sector breakdown:
- Finance: 14 stocks (OVER LIMIT by 2)
- IT: 10 stocks (OK)
- Auto: 8 stocks (OK)
- Pharma: 16 stocks (OVER LIMIT by 4)

Iteration 1:
  Worst sector: Pharma (excess=4, alphabetically latest)
  Remove lowest-MCap Pharma stock
  New size: 47, new limit: floor(0.25 × 47) = 11

Iteration 2:
  Pharma: 15 stocks (OVER by 4)
  Finance: 14 stocks (OVER by 3)
  Worst: Pharma → remove lowest
  New size: 46, new limit: 11

... [repeat until compliant]

Final: 43 stocks (5 MCap + 2 Sector removed)
```

---

## Configuration

Edit `portfolio_constraint.py` to modify:

```python
# File paths
RULES_PATH   = "assignment_investment_rules.csv"
MCAP_PATH    = "assignment_mcap.csv"
SECTOR_PATH  = "assignment_sector_data.csv"
OUTPUT_PATH  = "output.csv"
LOG_PATH     = "constraint_log.txt"
SUMMARY_PATH = "summary.csv"

# Constraint thresholds
MCAP_KEEP_PCT  = 0.80    # Keep top 80% → remove bottom 20%
SECTOR_MAX_PCT = 0.25    # Max 25% of portfolio per sector
```

---

## Performance

Typical execution on modern hardware:
- **Total time:** ~5 seconds
- **Strategies processed:** 100
- **Total (strategy × year) combinations:** 2,300
- **Removals:** ~150K stocks processed, ~70 removed total
- **Output size:** 2.4MB (output.csv), 1.2MB (summary.csv), 1.4MB (constraint_log.txt)

---

## Troubleshooting

### Error: "Input file not found"
- Verify all three input CSV files are in the same directory
- Check file names match exactly (including case)

### Error: "Rules file is empty"
- Ensure input CSVs have data (not just headers)
- Check CSV encoding is UTF-8

### Error: "Sector file must have at least 2 columns"
- Verify `assignment_sector_data.csv` has company name and sector columns

### Empty output.csv
- Check that input strategy lists parse correctly
- Look for parsing errors in `constraint_log.txt`

### Unexpected removals in summary.csv
- Check `constraint_log.txt` for detailed removal reasons
- Verify MCap thresholds and sector limits in code

---

## Future Enhancements

1. **Configurability:**
   - Accept MCap and sector thresholds via command-line arguments
   - Support custom input/output file paths

2. **Performance:**
   - Vectorize MCap filtering with NumPy
   - Use Polars for larger-scale processing

3. **Validation:**
   - Unit tests for constraint algorithms
   - Edge case handling (empty portfolios, missing sectors)
   - Data quality checks on input files

4. **Reporting:**
   - Visual dashboards of constraint impact
   - Sector concentration heatmaps
   - Comparative analysis across strategies

5. **Advanced Constraints:**
   - Company size diversification constraints
   - Liquidity constraints
   - Correlation-based constraints

---

## Dependencies

- **pandas** (1.0+): Data manipulation and CSV I/O
- **Python** (3.10+): Type hints and modern syntax
- **anthropic** (optional): For portfolio explanation engine only

---

## License & Attribution

Assignment FF26A1 – Portfolio Constraint Engine
Developed as part of FidelFolio investment portfolio analysis project.

---

## Support

For issues, questions, or improvements:
1. Check `constraint_log.txt` for detailed removal audit trail
2. Review `summary.csv` for before/after statistics
3. Examine the module docstrings in `portfolio_constraint.py`

