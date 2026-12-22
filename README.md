# Stock tracker

Private, single-user portfolio tracker for SGX (and US) holdings.

## Setup
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Use
Run from the project root, so Streamlit picks up `.streamlit/config.toml` (localhost only).

```powershell
python -m tracker import holdings.csv --replace
python -m tracker prices
python -m tracker show
streamlit run dashboard.py
```

CSV columns: `ticker,name,shares,avg_cost,currency,broker,sector` (see `holdings.example.csv`). Tickers use Yahoo format, e.g. `D05.SI`. Your own `holdings.csv` is gitignored.

## Test
```powershell
python -m pytest -q
```
