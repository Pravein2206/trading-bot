# Bitcoin paper-trading bots

Two bots each trade a **fake RM100** using real Bitcoin prices: a slow trend bot and a day trader. The project has no exchange login and cannot place a real order.

## Try it on your PC (about 2 minutes)

1. Install Python 3.9 or newer from python.org if you don't have it.
2. Double-click `run_on_windows.bat`. The bot runs once and the dashboard opens.

Your PC doesn't need to stay on. Each run catches up on every candle it missed, up to about 80 days for the trend bot and
29 days for the day bot.

## Run it automatically on GitHub

1. Create a new **public** GitHub repo. Upload everything in this folder, including the `.github` folder.
   If you tried it on your PC first, leave out `state.json`, `day_state.json`, `docs/data.js` and `docs/day.js` to start fresh.
2. Go to **Settings > Pages** and set **Source** to **GitHub Actions**.
3. Go to **Actions > Paper trading bot > Run workflow**.
4. When it turns green, your dashboard is at https://pravein2206.github.io/trading-bot/.

It then runs every 4 hours. GitHub can start runs late, which doesn't change the result. Use the PC version or
the GitHub version, not both: each one keeps its own account.

### Telegram (optional)

1. In Telegram, message **@BotFather**, send `/newbot`, and keep the token private.
2. Send your new bot any message. Get your chat ID by opening
   `https://api.telegram.org/botYOUR-TOKEN/getUpdates` in your browser and finding `"chat":{"id":...`.
3. In the repo, go to **Settings > Secrets and variables > Actions** and add `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.

You get a message for each trade, a summary each morning after 8am, and an alert if a run fails.
Never put the token in a file.

## Trend bot rules

| | |
|---|---|
| Buy | 20-candle average crosses above the 200-candle average (4-hour candles) |
| Sell | It crosses back below, or a candle closes 3% or more under the buy price |
| Size | At most half the balance |
| Daily limit | No new buy when the balance is down 3% that day |
| Cost | 0.2% assumed on every buy and sell |

Decisions use finished candles only. Trades fill at the next candle's opening price.

## Day bot rules

| | |
|---|---|
| Buy | At 5pm Malaysian time, if Bitcoin is higher than 6 hours earlier |
| Sell | At 8am the next morning, or if an hourly candle closes 2% or more under the buy price |
| Size and cost | Same as the trend bot: half the balance, 0.2% per buy and sell |

**It is here for comparison and is expected to lose.** We tested 60 day-trading versions
(`research/day_all_settings.csv`), and none made money after costs in either period. This one did best on
2018-2025, where it lost 63.5%. In the last 12 months it lost 32.3% over 182 trades and paid RM29.80 in fees.
Without fees it would have lost 2.4%.

## What the trend bot tests found

`research/studies_output.txt` has the full results. Tested on 2018 to 25 December 2026.

- Last 12 months, which were not used to choose the settings: bot +5.3%, holding -43.8%.
- **It lost to holding in every year Bitcoin rose** (2019, 2020, 2021, 2023, 2024). It won in every year Bitcoin fell.
- It lost money in 32% of 6-month periods. The worst was -10.3%.
- Re-choosing the settings every year made it worse (RM100 became RM531, against RM711 with fixed settings).
  So the bot updates its prices and trades, but never changes its own rules.
- On shuffled prices with no real trends, it made almost nothing. It depends on Bitcoin having long trends.

These are past results. They don't show that it will make money from here. Change the rules only by starting a
new test, because adjusting them after each loss makes the results meaningless.

## If something goes wrong

The bot stops without touching the account if prices are missing, stale or impossible, or if Kraken and Bitstamp
disagree by more than 2%. The next run catches up.

**Starting again:** delete `state.json` and `docs/data.js` for the trend bot, or `day_state.json` and `docs/day.js`
for the day bot, then run it. This resets that account to RM100.

Run the tests with `python -m unittest discover -s tests`.
