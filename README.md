# Kalshi Arbitrage Bot

**Pure intra-market arbitrage bot for Kalshi binary prediction markets.**

This bot detects and executes risk-free arbitrage opportunities when:
```
best_yes_bid + best_no_bid < 1.00 (after fees)
```

By buying both YES and NO at these prices, you guarantee a profit at resolution regardless of outcome.

## ⚠️ CRITICAL DISCLAIMERS

**READ CAREFULLY BEFORE USE:**

1. **FOR EDUCATIONAL/PERSONAL USE ONLY** - This software is provided as-is for learning purposes.

2. **NO WARRANTY** - There is ZERO guarantee of profit. Markets move fast, execution may fail, fees reduce margins, and opportunities are rare and fleeting.

3. **KALSHI TERMS OF SERVICE** - You are responsible for compliance with [Kalshi's Terms of Service](https://kalshi.com/terms). Automated trading may be subject to restrictions.

4. **API RATE LIMITS** - Excessive API usage may result in rate limiting or account suspension.

5. **CAPITAL RISK** - Partial fills, failed executions, or bugs could result in unhedged positions and losses.

6. **COMPETITION** - Arbitrage opportunities on regulated platforms are heavily competed for by sophisticated traders with better infrastructure.

7. **TAXES** - You are responsible for all tax obligations on trading gains.

8. **REGULATORY COMPLIANCE** - Ensure you are legally permitted to trade on Kalshi in your jurisdiction.

**USE AT YOUR OWN RISK. THE AUTHORS ASSUME NO LIABILITY.**

---

## 🎯 Strategy Overview

### How It Works

1. **Market Selection**: Scans for short-term markets (resolving in 1-4 hours) to minimize capital lockup
   - Live sports (quarters, halves, innings)
   - Hourly weather events
   - Fast-resolving news/political events

2. **Arbitrage Detection**: Monitors real-time orderbooks via WebSocket for opportunities where:
   ```
   cost = (yes_bid + no_bid) * contracts < 1.00 * contracts
   profit = payout - cost - fees > threshold
   ```

3. **Execution**: Simultaneously buys YES and NO at best bids via concurrent limit orders

4. **Resolution**: One side pays $1.00 per contract, guaranteeing profit regardless of outcome

### Fee Calculation

Kalshi charges approximately **7% of contracts × price × (1 - price)** per side, rounded up to nearest cent:
```python
fee = ceil(0.07 * contracts * price * (1 - price) * 100) / 100
```

The bot accounts for fees on both YES and NO sides when calculating net profit.

---

## 🚀 Quick Start

### Prerequisites

- Python 3.8+
- Kalshi account with API access
- Sufficient account balance

### Installation

1. **Clone the repository:**
   ```bash
   git clone <repository-url>
   cd Kalshi
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment:**
   ```bash
   cp .env.example .env
   # Edit .env with your credentials and settings
   ```

4. **Set Kalshi credentials in `.env`:**
   ```bash
   KALSHI_EMAIL=your_email@example.com
   KALSHI_PASSWORD=your_password
   ```

5. **Run in dry-run mode (recommended first):**
   ```bash
   DRY_RUN=True python main.py
   ```

6. **Run with real trading (CAREFULLY):**
   ```bash
   DRY_RUN=False python main.py
   ```

### Running Tests

```bash
python -m unittest discover tests
```

---

## ⚙️ Configuration

All configuration is via environment variables in `.env` file:

### Required Settings

| Variable | Description | Example |
|----------|-------------|---------|
| `KALSHI_EMAIL` | Your Kalshi account email | `user@example.com` |
| `KALSHI_PASSWORD` | Your Kalshi account password | `your_password` |

### Trading Parameters

| Variable | Default | Description |
|----------|---------|-------------|
| `MIN_PROFIT_THRESHOLD` | `0.02` | Minimum 2% net profit after fees |
| `MAX_CONTRACTS_PER_TRADE` | `100` | Maximum contracts per arbitrage |
| `MAX_LOCK_HOURS` | `4.0` | Only trade markets resolving within 4 hours |

### Risk Controls

| Variable | Default | Description |
|----------|---------|-------------|
| `MAX_EXPOSURE_PER_MARKET` | `500` | Max total contracts per market |
| `MAX_TOTAL_EXPOSURE` | `2000` | Max total contracts across all markets |
| `CIRCUIT_BREAKER_LOSS` | `100.0` | Pause if losses exceed $100 |

### Operational Modes

| Variable | Default | Description |
|----------|---------|-------------|
| `DRY_RUN` | `True` | If `True`, logs trades without executing |
| `ENABLE_TELEGRAM` | `False` | Enable Telegram notifications |
| `LOG_LEVEL` | `INFO` | Logging verbosity (DEBUG/INFO/WARNING/ERROR) |

---

## 📊 Architecture

### Module Overview

```
src/
├── config.py              # Configuration management
├── api_client.py          # Kalshi REST API client with auth
├── fee_calculator.py      # Fee calculation and profit analysis
├── market_scanner.py      # Short-term market filtering
├── websocket_manager.py   # Real-time orderbook via WebSocket
├── arb_detector.py        # Arbitrage opportunity detection
├── executor.py            # Order placement and fill monitoring
├── risk_manager.py        # Position tracking and circuit breakers
├── alerts.py              # Logging and Telegram notifications
└── bot.py                 # Main orchestrator
```

### Key Components

1. **API Client** (`api_client.py`)
   - REST API authentication with token management
   - Automatic token refresh (24-hour expiry)
   - Retry logic for network errors

2. **Market Scanner** (`market_scanner.py`)
   - Fetches open markets from Kalshi
   - Filters by resolution time (<4 hours)
   - Identifies short-term keywords (quarter, hour, live, etc.)

3. **WebSocket Manager** (`websocket_manager.py`)
   - Real-time orderbook subscriptions
   - Handles snapshots and deltas
   - Automatic reconnection

4. **Arbitrage Detector** (`arb_detector.py`)
   - Analyzes orderbook for opportunities
   - Calculates optimal size considering volume and fees
   - Validates profit margin meets threshold

5. **Executor** (`executor.py`)
   - Concurrent order placement (YES + NO)
   - Retry logic with exponential backoff
   - Fill monitoring via API polling

6. **Risk Manager** (`risk_manager.py`)
   - Tracks positions and exposure
   - Enforces per-market and total limits
   - Circuit breaker on losses

---

## 🔍 How to Use

### Dry-Run Mode (Recommended First)

Start with `DRY_RUN=True` to observe the bot's behavior:

```bash
python main.py
```

The bot will:
- Scan for short-term markets
- Subscribe to orderbooks
- Detect opportunities
- **LOG (but not execute)** trades
- Show hypothetical profits

**Example output:**
```
2026-01-09 10:30:15 | INFO     | OPPORTUNITY DETECTED: ARB NBA-Q1-RESULT: YES@0.420 + NO@0.560 = 0.980 | Size=100 | Net=$1.15 (1.17%)
2026-01-09 10:30:15 | INFO     | [DRY RUN] Would execute: ...
```

### Live Trading (Use Caution)

Once comfortable, switch to live trading:

```bash
DRY_RUN=False python main.py
```

**Monitor carefully:**
- Check logs for execution results
- Verify positions are hedged (equal YES and NO)
- Monitor account balance
- Be ready to stop if issues arise (Ctrl+C)

### Telegram Alerts (Optional)

Get real-time notifications:

1. Create a Telegram bot via [@BotFather](https://t.me/botfather)
2. Get your chat ID via [@userinfobot](https://t.me/userinfobot)
3. Set in `.env`:
   ```bash
   ENABLE_TELEGRAM=True
   TELEGRAM_TOKEN=your_bot_token
   TELEGRAM_CHAT_ID=your_chat_id
   ```

You'll receive alerts for:
- 💰 Arbitrage opportunities detected
- ✅ Successful executions
- ❌ Failed executions
- 🛑 Circuit breaker triggers

---

## 📈 Expected Performance

### Opportunity Frequency

**Realistic Expectations:**
- Arbitrage opportunities on regulated platforms like Kalshi are **rare**
- When they appear, they're **fleeting** (seconds)
- Heavy competition from HFT/quant firms

**Typical scenarios:**
- **Busy periods** (live sports, breaking news): 0-3 opportunities/hour
- **Quiet periods**: 0-1 opportunities/day
- **Most days**: Zero opportunities meeting profit threshold

### Profit Margins

After fees, expect:
- **Typical margin**: 1-3% per successful arbitrage
- **Best case**: 5%+
- **Minimum viable** (with 2% threshold): ~2%

### Capital Efficiency

- **Short-term focus** (1-4 hours) minimizes lockup
- Can recycle capital multiple times per day
- But opportunities are sparse

**Reality check:** This is not a high-frequency gold mine. It's a patient, opportunistic strategy.

---

## 🛡️ Risk Management

### Built-In Safeguards

1. **Position Tracking**: Monitors YES/NO balance per market
2. **Exposure Limits**: Per-market and total contract caps
3. **Circuit Breaker**: Auto-pause on losses exceeding threshold
4. **Dry-Run Mode**: Test without real trades
5. **Validation**: Double-checks calculations before execution

### Manual Safeguards (Your Responsibility)

1. **Start small** - Test with minimum contracts
2. **Monitor closely** - Watch first few executions
3. **Check positions** - Verify hedges are balanced
4. **Set conservative limits** - Don't over-leverage
5. **Understand fees** - They eat into thin margins
6. **Have kill switch ready** - Ctrl+C stops immediately

### Partial Fill Risk

If only one side (YES or NO) fills, you have **unhedged exposure**:
- Could lose if wrong outcome occurs
- Bot logs warnings for unhedged positions
- Manual intervention may be needed

**Mitigation:**
- Use aggressive limit orders (at best bid)
- Cancel unfilled side quickly
- Monitor fill rates

---

## 🐛 Troubleshooting

### Authentication Errors

```
ERROR | Authentication failed
```
**Fix:** Verify `KALSHI_EMAIL` and `KALSHI_PASSWORD` in `.env`

### WebSocket Disconnections

```
WARNING | WebSocket connection closed
```
**Fix:** Bot auto-reconnects. If persistent, check network/firewall.

### No Opportunities Found

```
INFO | No short-term markets found
```
**Reasons:**
- No markets resolving within 4 hours
- All opportunities already arbitraged away
- Profit margins below threshold

### Order Placement Failures

```
ERROR | Failed to create order
```
**Reasons:**
- Insufficient balance
- Market closed/paused
- Rate limiting
- Invalid price (outside 1-99 cents)

### Circuit Breaker Triggered

```
ERROR | CIRCUIT BREAKER TRIGGERED
```
**Action:** Review positions, check for bugs, reset manually if safe.

---

## 📚 API Documentation

This bot uses the official Kalshi API v2:
- **Base URL**: `https://trading-api.kalshi.com/trade-api/v2`
- **WebSocket**: `wss://trading-api.kalshi.com/trade-api/ws/v2`
- **Docs**: [https://docs.kalshi.com](https://docs.kalshi.com)

### Key Endpoints Used

- `POST /login` - Authentication
- `GET /markets` - Fetch markets
- `GET /markets/{ticker}/orderbook` - Get orderbook
- `POST /portfolio/orders` - Place order
- `GET /portfolio/fills` - Check fills
- `GET /portfolio/positions` - Check positions

---

## 🧪 Testing

Run unit tests:
```bash
python -m unittest discover tests
```

**Tests cover:**
- Fee calculation accuracy
- Arbitrage detection logic
- Profit margin calculations
- Edge cases (zero volume, invalid prices, etc.)

---

## 🚨 Known Limitations

1. **No historical backtesting** - Can't test on past data
2. **Execution latency** - Network delays may cause missed opportunities
3. **Partial fills** - Both sides may not fill simultaneously
4. **API rate limits** - Excessive requests throttled
5. **Competition** - Professional market makers dominate
6. **Market impact** - Large orders may move prices

---

## 📞 Support

- **Issues**: Report bugs via GitHub Issues
- **Questions**: See [Kalshi Help Center](https://help.kalshi.com)
- **API**: [Kalshi API Docs](https://docs.kalshi.com)

---

## 📜 License

This software is provided "as-is" without warranty. Use at your own risk.

---

## 🙏 Acknowledgments

Built for educational purposes to demonstrate:
- Prediction market arbitrage mechanics
- Async Python architecture
- WebSocket real-time data handling
- Risk management in automated trading

**Good luck, trade responsibly, and may the arbitrage be ever in your favor!** 🚀

---

## Sources

- [Kalshi API Documentation](https://docs.kalshi.com)
- [Quick Start: WebSockets - API Documentation](https://docs.kalshi.com/getting_started/quick_start_websockets)
- [Kalshi API Help Center](https://help.kalshi.com/kalshi-api)
