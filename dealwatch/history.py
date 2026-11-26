from datetime import date, timedelta
from statistics import median_low

LOOKBACK_DAYS = 90
MIN_BASELINE_DAYS = 3
IST_OFFSET_SECONDS = 19800
EPOCH_DATE = date(1970, 1, 1)


def india_day(timestamp):
    return (timestamp + IST_OFFSET_SECONDS) // 86400


def display_day(day):
    return (EPOCH_DATE + timedelta(days=day)).isoformat()


def assess(price, previous_prices):
    result = {
        "days": len(previous_prices),
        "lowest_paise": min(previous_prices, default=None),
        "baseline_paise": None,
        "drop_bps": None,
        "status": "insufficient_history",
    }
    if len(previous_prices) < MIN_BASELINE_DAYS:
        return result
    baseline = median_low(previous_prices)
    # Compare checkout prices in paise. The advertised MRP is display data.
    drop = (baseline - price) * 10000 // baseline if baseline else 0
    result.update(
        baseline_paise=baseline,
        drop_bps=drop,
        status="below_typical" if drop > 0 else "at_or_above_typical",
    )
    return result
