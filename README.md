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
python -m tracker brief         # AI brief; billed API call
streamlit run dashboard.py
```

CSV columns: `ticker,name,shares,avg_cost,currency,broker,sector` (see `holdings.example.csv`). Tickers use Yahoo format, e.g. `D05.SI`. Your own `holdings.csv` is gitignored.

## News
News comes from Google News and Business Times RSS. The dashboard only shows what is stored, so click **Refresh news** or run the `news` command first.

Copy `aliases.example.toml` to `aliases.toml` (gitignored) and set the names to search for each ticker and the keywords for each sector. A ticker that isn't listed is searched by its company name.

## AI brief
`brief` uses the stored prices and news, so run `prices` and `news` first. It sends tickers, names, sectors, daily price changes and article text to the Claude API, not share counts or costs.

Sign in with `ant auth login` (ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart), or set `ANTHROPIC_API_KEY` in `.env` (see `.env.example`). `ANTHROPIC_MODEL` changes the model.

## Test
```powershell
python -m pytest -q
```
