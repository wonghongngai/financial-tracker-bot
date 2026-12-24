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
python -m tracker news          # or: python -m tracker news D05.SI
streamlit run dashboard.py
```

CSV columns: `ticker,name,shares,avg_cost,currency,broker,sector` (see `holdings.example.csv`). Tickers use Yahoo format, e.g. `D05.SI`. Your own `holdings.csv` is gitignored.

## News
News comes from Google News and Business Times RSS. The dashboard only shows what is stored, so click **Refresh news** or run the `news` command first.

Copy `aliases.example.toml` to `aliases.toml` (gitignored) and set the names to search for each ticker and the keywords for each sector. A ticker that isn't listed is searched by its company name.

## Test
```powershell
python -m pytest -q
```
