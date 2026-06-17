# Streamlit Investment Dashboard

This is a beginner-friendly Streamlit investment dashboard.

## What the app does

- Reads your portfolio from `portfolio.csv`
- Uses yfinance for existing portfolio prices and charts
- Includes a Finnhub quote test page
- Shows macro market data
- Shows market and stock news
- Includes a watchlist and alerts

## Run locally

Install the packages:

```bash
pip install -r requirements.txt
```

Start the app:

```bash
python3 -m streamlit run app.py
```

## Local Finnhub API key

For local development, create a `.env` file:

```txt
FINNHUB_API_KEY=your_api_key_here
```

Do not upload `.env` to GitHub. It is ignored by `.gitignore`.

## Deploy to Streamlit Community Cloud

1. Create a GitHub repository.
2. Upload these project files to GitHub.
3. Make sure `.env` is not uploaded.
4. Go to Streamlit Community Cloud.
5. Create a new app from your GitHub repository.
6. Set the main file path to:

```txt
app.py
```

7. Open the app settings.
8. Add this secret in Streamlit Cloud:

```toml
FINNHUB_API_KEY = "your_api_key_here"
```

9. Deploy the app.

## Important security note

Never put real API keys directly inside `app.py`, `README.md`, or GitHub.
Use Streamlit secrets online and `.env` locally.
