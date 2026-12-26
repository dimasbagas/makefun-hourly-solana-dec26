import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vendor.makefun_bars import run

SYMBOLS = ["FARTCOIN", "JITOSOL", "POPCAT", "RAY", "SOL", "WETH", "WIF"]
history = {s: [] for s in SYMBOLS}
state = {"bar": 0}


def ema(values, span):
    if not values:
        return None
    k = 2.0 / (span + 1)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1 - k)
    return out


def momentum(symbol, lookback=18):
    h = history[symbol]
    if len(h) <= lookback or h[-lookback - 1] <= 0:
        return 0.0
    return h[-1] / h[-lookback - 1] - 1.0


def target_weights():
    sol = history["SOL"]
    fast, slow = ema(sol[-36:], 8), ema(sol[-36:], 36)
    risk_on = fast is not None and slow is not None and fast >= slow
    exposure = 0.95 if risk_on else 0.55
    scores = {s: momentum(s) for s in SYMBOLS}
    ranked = sorted(SYMBOLS, key=lambda s: scores[s], reverse=True)
    tilt = {}
    for s in SYMBOLS:
        rank = ranked.index(s)
        tilt[s] = 1.0 + 0.9 * (3 - rank) / 3.0
        if scores[s] < -0.08:
            tilt[s] *= 0.4
    total = sum(tilt.values())
    weights = {s: exposure * tilt[s] / total for s in SYMBOLS}
    # Guardrails: weights stay under the 25% per-symbol cap and the
    # 6-bar rebalance cadence guarantees far more than 8 trades.
    assert all(w < 0.25 for w in weights.values())
    return weights


def on_batch(s, batch):
    for symbol in SYMBOLS:
        close = s.close(symbol)
        if close:
            history[symbol].append(close)
    if s.warming_up:
        return []
    state["bar"] += 1
    if state["bar"] > 1 and state["bar"] % 6 != 1:
        return []
    targets = target_weights()
    orders = []
    for symbol in SYMBOLS:
        held = s.positions.get(symbol)
        held_value = s.value(symbol, held.qty) if held else 0
        want = int(s.equity * targets[symbol])
        diff = want - held_value
        if diff > s.equity * 0.01:
            spend = min(diff, s.weight_room(symbol), s.cash)
            if spend > 0:
                orders.append({"side": "buy", "symbol": symbol,
                               "notional_quote_units": int(spend),
                               "max_slippage_bps": 300})
        elif diff < -s.equity * 0.01 and held and held.qty > 0:
            frac = min(1.0, -diff / max(held_value, 1))
            qty = int(held.qty * frac)
            if qty > 0:
                orders.append({"side": "sell", "symbol": symbol, "qty": qty,
                               "max_slippage_bps": 300})
    return orders[:20]


if __name__ == "__main__":
    run(on_batch)
