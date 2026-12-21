"""Phase 1 test set. Aliases also drive relevance matching in later phases."""

TICKERS = [
    {
        "ticker": "D05.SI",
        "name": "DBS Group Holdings",
        "sector": "Singapore banks",
        "aliases": ["DBS", "DBS Group", "DBS Bank"],
        "sector_keywords": [
            "Singapore banks",
            "Singapore bank",
            "local banks",
            "Singapore lenders",
        ],
    },
    {
        "ticker": "O39.SI",
        "name": "Oversea-Chinese Banking Corporation",
        "sector": "Singapore banks",
        "aliases": ["OCBC", "OCBC Bank", "Oversea-Chinese Banking"],
        "sector_keywords": [
            "Singapore banks",
            "Singapore bank",
            "local banks",
            "Singapore lenders",
        ],
    },
    {
        "ticker": "U11.SI",
        "name": "United Overseas Bank",
        "sector": "Singapore banks",
        "aliases": ["UOB", "United Overseas Bank"],
        "sector_keywords": [
            "Singapore banks",
            "Singapore bank",
            "local banks",
            "Singapore lenders",
        ],
    },
    {
        "ticker": "Z74.SI",
        "name": "Singapore Telecommunications",
        "sector": "Singapore telecoms",
        "aliases": ["Singtel", "Singapore Telecommunications"],
        "sector_keywords": [
            "telco",
            "telcos",
            "telecom",
            "telecoms",
            "Singapore telecom",
        ],
    },
    {
        "ticker": "C38U.SI",
        "name": "CapitaLand Integrated Commercial Trust",
        "sector": "S-REITs",
        "aliases": [
            "CICT",
            "CapitaLand Integrated Commercial Trust",
            "CapitaLand Integrated",
        ],
        "sector_keywords": ["S-Reit", "S-Reits", "Singapore Reits", "Singapore Reit"],
    },
    {
        "ticker": "ES3.SI",
        "name": "SPDR Straits Times Index ETF",
        "sector": "Singapore equities",
        "aliases": ["STI ETF", "Straits Times Index", "STI"],
        "sector_keywords": ["Singapore stocks", "Singapore shares", "SGX"],
    },
]
