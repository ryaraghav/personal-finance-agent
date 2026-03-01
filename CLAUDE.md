# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Environment Setup

```bash
python3 -m venv myvenv
source myvenv/bin/activate
pip install -r requirements.txt

# Required API keys in .env
ANTHROPIC_API_KEY=...   # for classify_by_merchant.py
GOOGLE_API_KEY=...      # for the ADK agent (NL2SQL)

# Optional: override the classified transactions file path
FINANCE_DB_PATH=/path/to/classified_transactions.csv
```

## Common Commands

```bash
# Full pipeline: standardize → classify → query
python standardize_csv.py data/1_raw_bank_exports/*.csv
python classify_by_merchant.py

# Launch the NL2SQL agent
adk web          # interactive web UI (Google ADK)
adk run agent    # CLI mode

# Streamlit UI (alternative to adk web)
streamlit run app.py

# Corporate finance: budget variance pipeline
python core/calculate_variance.py
python core/map_to_budget.py

# Run evals against golden dataset
FINANCE_DB_PATH=evals/golden_transactions.csv python evals/run_evals.py
```

## Architecture

This project has two distinct use cases that share infrastructure:

### 1. Personal Finance (Transaction Analysis)
A pipeline that ingests raw bank CSVs, standardizes them, and enables NL2SQL querying.

- **`bank_adapters.py`** — Per-bank adapter classes (`ChaseCreditAdapter`, `CitiAdapter`, `BofAAdapter`, `SFCUAdapter`, `ChaseCheckingAdapter`). Each implements `can_handle()` for auto-detection and `parse()` to emit a unified schema. Add new banks here.
- **`standardize_csv.py`** — Runs adapters against raw CSVs, outputs to `data/2_standardized/`.
- **`classify_by_merchant.py`** — Groups transactions by unique merchant (not per-transaction), batches 50 merchants per Claude API call, and writes category + subcategory back to all matching rows. Output goes to `data/3_classified/`.
- **`categories.json`** — Source of truth for the 21-category taxonomy used during AI classification.
- **`recategorize.py`** — Applies manual overrides from `data/config/category_overrides.csv`.

### 2. Corporate Finance (Budget Variance)
A pipeline for FP&A-style budget vs. actuals analysis using GL data.

- **`core/calculate_variance.py`** — `VarianceCalculator` class: joins `gl_actuals.csv` + `budget_plan.csv` on `(account_code, period, entity)`, computes `variance_amount` and `variance_pct`.
- **`core/map_to_budget.py`** — `BudgetLineMapper` class: rolls up GL-level variance into executive-level budget line items.
- **`mock_corp_fin_data/budget_samples/`** — Mock GL actuals, budget plan, and variance output CSVs.

### NL2SQL Agent (`agent/`)
Built with Google ADK (`google-adk`). The LLM model is `gemini-2.0-flash`.

- **`agent/agent.py`** — Root agent (`root_agent`). Currently a `SequentialAgent` wrapping only the nl2sql subagent. `active_agent` toggles between `nl2sql_agent` (v2, semantic layer) and `nl2sql_agent_v1` (basic prompt).
- **`agent/subagents/nl2sql/agent.py`** — Loads the classified CSV at import time (either from `FINANCE_DB_PATH` or the most recent `data/3_classified/classified_by_merchant_*.csv`). Registers `execute_sql_tool` which enforces read-only SQL.
- **`agent/subagents/insights/`** — `response_agent`: an `LlmAgent` for post-processing SQL results into natural language (currently unused in the main pipeline).
- **`agent/subagents/outlier_finder/`** — Stub subagent for anomaly detection.
- **`agent/config/semantic_layer.yaml`** — Field-level schema annotations (types, business rules, valid values) injected into the v2 NL2SQL prompt.
- **`agent/config/sql_examples.yaml`** — Few-shot SQL examples injected into the v2 NL2SQL prompt.
- **`app.py`** — Streamlit chat UI wrapping the same `root_agent`.

### Evals (`evals/`)
- **`evals/run_evals.py`** — Async runner using `google.adk.Runner`. Loads test cases from `evals/test_cases.csv`, runs them against the agent, and validates answers using `AnswerValidator` (supports `numeric`, `count`, `contains`, `no_data` answer types). Results saved as JSON in `evals/results/`.
- **`evals/golden_transactions.csv`** — Synthetic dataset used as the eval ground truth. Point `FINANCE_DB_PATH` here when running evals.

## Key Conventions

- The NL2SQL table is always named `my_df` (a DuckDB in-memory table over a pandas DataFrame).
- Amount convention: **negative = expense, positive = income/credit**.
- The nl2sql subagent loads the CSV at module import time — restarting the agent is required after data changes.
- To toggle between NL2SQL v1 and v2 prompts, change `active_agent` in `agent/agent.py`.
- The `agent/` directory must be a Python package (has `__init__.py`) for ADK to discover `root_agent`.
