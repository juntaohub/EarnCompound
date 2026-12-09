# /// script
# requires-python = ">=3.10"
# dependencies = ["akshare", "pandas"]
# ///
"""
国内期货取数（AkShare）+ 规则书 v0.2 状态判定

用法：
    uv run tools/fetch_futures.py                     # 默认 SR2705 SA2705
    uv run tools/fetch_futures.py SR2705 SR2701 FG2705
    uv run tools/fetch_futures.py SA2705 --no-save    # 只打印，不存 CSV

数据源：AkShare（底层为新浪期货，非官方接口，可能延迟或失效）。
仅用于复盘与辅助判断，不构成投资建议。
"""
from __future__ import annotations

import argparse
import sys

import akshare as ak
import pandas as pd

from rulebook import print_report


def _normalize(df: pd.DataFrame, time_cols: list[str]) -> pd.DataFrame:
    df = df.copy()
    for c in time_cols:
        if c in df.columns:
            df = df.rename(columns={c: "time"})
            break
    df["time"] = pd.to_datetime(df["time"])
    for c in ["open", "high", "low", "close", "volume", "hold"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def fetch_daily(symbol: str) -> pd.DataFrame:
    return _normalize(ak.futures_zh_daily_sina(symbol=symbol), ["date", "datetime"])


def fetch_minute(symbol: str, period: str) -> pd.DataFrame:
    return _normalize(ak.futures_zh_minute_sina(symbol=symbol, period=period), ["datetime", "date"])


def main() -> None:
    p = argparse.ArgumentParser(description="期货取数（AkShare）+ 规则书状态判定")
    p.add_argument("symbols", nargs="*", default=["SR2705", "SA2705"], help="合约代码，如 SR2705")
    p.add_argument("--no-save", action="store_true", help="不保存 CSV")
    args = p.parse_args()

    failed = []
    for s in args.symbols:
        s = s.upper()
        try:
            print_report(s, fetch_daily(s), fetch_minute(s, "60"), fetch_minute(s, "5"), save=not args.no_save)
        except Exception as e:  # 单个合约失败不影响其它
            failed.append(s)
            print(f"\n{s} 取数失败：{type(e).__name__}: {e}", file=sys.stderr)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
