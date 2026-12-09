"""
规则书 v0.2 的指标与状态判定（R-3 / R-4），与数据源无关。

输入 DataFrame 需包含列：time, open, high, low, close, volume，可选 hold（持仓量）。
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd

MA_N = 20
ATR_N = 14
SWING_K = 2           # 摆动点：左右各 2 根（R-8.2）
KEY_ZONE_ATR = 0.3    # 关键位宽度 = 0.3 × 1 小时 ATR（R-4.2）

OUT_DIR = Path(__file__).resolve().parent.parent / "data"


# ---------------------------------------------------------------- 指标
def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    df = df.sort_values("time").reset_index(drop=True).copy()
    df["ma20"] = df["close"].rolling(MA_N).mean()

    ema12 = df["close"].ewm(span=12, adjust=False).mean()
    ema26 = df["close"].ewm(span=26, adjust=False).mean()
    df["dif"] = ema12 - ema26
    df["dea"] = df["dif"].ewm(span=9, adjust=False).mean()
    df["macd"] = 2 * (df["dif"] - df["dea"])  # 国内软件口径

    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [df["high"] - df["low"], (df["high"] - prev_close).abs(), (df["low"] - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    df["atr"] = tr.rolling(ATR_N).mean()

    # 摆动点：低于（高于）左右各 K 根；右侧第 K 根收盘后才确认，所以最后 K 根不会被标记
    lows, highs = df["low"], df["high"]
    is_sl = pd.Series(True, index=df.index)
    is_sh = pd.Series(True, index=df.index)
    for i in range(1, SWING_K + 1):
        is_sl &= (lows < lows.shift(i)) & (lows < lows.shift(-i))
        is_sh &= (highs > highs.shift(i)) & (highs > highs.shift(-i))
    df["swing_low"] = is_sl.fillna(False)
    df["swing_high"] = is_sh.fillna(False)

    if "hold" in df.columns:
        df["hold_chg"] = df["hold"].diff()
    return df


# ---------------------------------------------------------------- 判定
def trend_state(df: pd.DataFrame) -> tuple[str, str]:
    """R-3.1 / R-3.2：收盘相对 MA20 + MA20 方向或最近摆动点是否被破。"""
    last = df.iloc[-1]
    if pd.isna(last["ma20"]):
        return "数据不足", "MA20 尚未形成"
    ma_slope = df["ma20"].iloc[-1] - df["ma20"].iloc[-4]  # 近 3 根的斜率
    sl = df[df["swing_low"]]
    sh = df[df["swing_high"]]
    low_intact = len(sl) > 0 and df["low"].iloc[sl.index[-1] + 1:].min() >= sl["low"].iloc[-1]
    high_intact = len(sh) > 0 and df["high"].iloc[sh.index[-1] + 1:].max() <= sh["high"].iloc[-1]

    above = last["close"] > last["ma20"]
    detail = (
        f"收盘 {last['close']:.0f} {'>' if above else '<='} MA20 {last['ma20']:.1f}，"
        f"MA20 {'向上' if ma_slope > 0 else '向下' if ma_slope < 0 else '走平'}（3 根变化 {ma_slope:+.1f}）"
    )
    if above and (ma_slope > 0 or low_intact):
        return "多头", detail
    if not above and (ma_slope < 0 or high_intact):
        return "空头", detail
    return "震荡", detail


def macd_filter(df: pd.DataFrame) -> str:
    """R-3.3：零轴位置 + 简单背离检测（最近两个摆动点）。"""
    last = df.iloc[-1]
    if last["dif"] > 0 and last["macd"] > 0:
        zone = "零轴上方（只允许做多）"
    elif last["dif"] < 0 and last["macd"] < 0:
        zone = "零轴下方（只允许做空）"
    else:
        zone = "零轴附近缠绕（视为震荡）"

    notes = []
    sh = df[df["swing_high"]].tail(2)
    if len(sh) == 2 and sh["high"].iloc[1] > sh["high"].iloc[0] and sh["dif"].iloc[1] < sh["dif"].iloc[0]:
        notes.append("顶背离")
    sl = df[df["swing_low"]].tail(2)
    if len(sl) == 2 and sl["low"].iloc[1] < sl["low"].iloc[0] and sl["dif"].iloc[1] > sl["dif"].iloc[0]:
        notes.append("底背离")
    return f"DIF {last['dif']:.1f} / 柱 {last['macd']:.1f}，{zone}" + (f"，⚠ {'、'.join(notes)}" if notes else "")


def key_levels(daily: pd.DataFrame, h1: pd.DataFrame, n: int = 3) -> list[str]:
    """R-4.1：日线 / 1 小时最近摆动点 + 前一日高低。"""
    price = h1["close"].iloc[-1]
    out = []
    for name, df in [("日线", daily), ("1小时", h1)]:
        for _, r in df.loc[df["swing_high"], ["time", "high"]].tail(n).iterrows():
            out.append((r["high"], f"{name}摆动高 {r['high']:.0f}（{r['time']:%m-%d %H:%M}）"))
        for _, r in df.loc[df["swing_low"], ["time", "low"]].tail(n).iterrows():
            out.append((r["low"], f"{name}摆动低 {r['low']:.0f}（{r['time']:%m-%d %H:%M}）"))
    if len(daily) >= 2:
        prev = daily.iloc[-2]
        out.append((prev["high"], f"前一日高 {prev['high']:.0f}"))
        out.append((prev["low"], f"前一日低 {prev['low']:.0f}"))
    out.sort(key=lambda x: x[0], reverse=True)
    return [f"{'▲' if lv > price else '▼'} {txt}（距现价 {lv - price:+.0f}）" for lv, txt in out]


# ---------------------------------------------------------------- 报告
def print_report(
    symbol: str,
    daily: pd.DataFrame,
    h1: pd.DataFrame,
    m5: pd.DataFrame,
    save: bool = True,
    quote_line: str | None = None,
) -> None:
    daily, h1, m5 = add_indicators(daily), add_indicators(h1), add_indicators(m5)
    print(f"\n{'=' * 64}\n{symbol}\n{'=' * 64}")
    if quote_line:
        print(quote_line)

    d = daily.iloc[-1]
    print(f"最新日线 {d['time']:%Y-%m-%d}  开 {d['open']:.0f} 高 {d['high']:.0f} 低 {d['low']:.0f} 收 {d['close']:.0f}")
    if "hold" in daily.columns and len(daily) >= 2:
        chg_pct = (d["close"] / daily["close"].iloc[-2] - 1) * 100
        print(f"  涨跌 {chg_pct:+.2f}%  成交 {d['volume']:.0f}  持仓 {d['hold']:.0f}（{d['hold_chg']:+.0f}）")
    print(f"最新 5 分钟 {m5['time'].iloc[-1]:%m-%d %H:%M}  收 {m5['close'].iloc[-1]:.0f}")

    ds, dd = trend_state(daily)
    hs, hd = trend_state(h1)
    print(f"\n[R-3.1 日线] {ds}：{dd}")
    print(f"[R-3.2 1小时] {hs}：{hd}")
    print(f"[R-3.3 1小时MACD] {macd_filter(h1)}")

    atr_h1 = h1["atr"].iloc[-1]
    print(f"\n[ATR] 日线 {daily['atr'].iloc[-1]:.1f}  1小时 {atr_h1:.1f}  5分钟 {m5['atr'].iloc[-1]:.1f}")
    print(f"[R-4.2] 关键位区域宽度 ≈ {atr_h1 * KEY_ZONE_ATR:.1f}")
    print("\n[R-4.1 关键位]（由高到低）")
    for line in key_levels(daily, h1):
        print("  " + line)

    print("\n[近 5 日持仓变化]")
    cols = [c for c in ["time", "close", "volume", "hold", "hold_chg"] if c in daily.columns]
    print(daily[cols].tail(5).to_string(index=False))

    if save:
        OUT_DIR.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d")
        safe = symbol.replace("@", "_").replace(".", "_")
        for tag, df in [("1d", daily), ("60m", h1), ("5m", m5)]:
            df.to_csv(OUT_DIR / f"{safe}_{tag}_{stamp}.csv", index=False)
        print(f"\nCSV 已保存到 {OUT_DIR}")
