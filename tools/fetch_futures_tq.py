# /// script
# requires-python = ">=3.10"
# dependencies = ["tqsdk", "pandas"]
# ///
"""
国内期货取数（天勤 TqSdk）+ 规则书 v0.2 状态判定

准备：
    1. 在 https://account.shinnytech.com/ 注册免费的快期账户
    2. 账号密码放环境变量（不要写进代码或提交到仓库）：
           export TQ_USER=你的快期账号
           export TQ_PASSWORD=你的密码

用法：
    uv run tools/fetch_futures_tq.py                      # 默认 SR2705 SA2705
    uv run tools/fetch_futures_tq.py SR2705 eg2705 rb2705
    uv run tools/fetch_futures_tq.py KQ.m@CZCE.SR         # 主力连续合约
    uv run tools/fetch_futures_tq.py SA2705 --no-save

合约写法：可以写习惯的 SR2705 / eg2705，脚本会转换成天勤格式
（郑商所用 3 位年月：CZCE.SR705；大商所/上期所用 4 位：DCE.eg2705、SHFE.rb2705）。
也可以直接写天勤格式，如 CZCE.SR705、KQ.m@CZCE.SR。

仅用于复盘与辅助判断，不构成投资建议。
"""
from __future__ import annotations

import argparse
import os
import re
import sys

import pandas as pd
from tqsdk import TqApi, TqAuth

from rulebook import print_report

# 品种 → 交易所（覆盖规则书品种池和常见品种，缺的可以自己补）
EXCHANGE = {
    "CZCE": {"SR", "SA", "FG", "MA", "TA", "CF", "AP", "RM", "OI", "UR", "SF", "SM", "PF", "PK", "CJ", "SH", "PX"},
    "DCE": {"eg", "v", "jd", "m", "y", "p", "c", "cs", "a", "i", "j", "jm", "l", "pp", "eb", "pg", "lh", "lg"},
    "SHFE": {"rb", "hc", "cu", "al", "zn", "ni", "sn", "pb", "au", "ag", "ru", "bu", "fu", "sp", "ss", "ao", "br"},
    "INE": {"sc", "lu", "nr", "bc", "ec"},
    "GFEX": {"si", "lc", "ps"},
}

DATA_LEN = {"1d": 200, "60m": 500, "5m": 500}
DURATION = {"1d": 86400, "60m": 3600, "5m": 300}


def to_tq_symbol(code: str) -> str:
    """SR2705 → CZCE.SR705；eg2705 → DCE.eg2705；已是天勤格式则原样返回。"""
    if "." in code:
        return code
    m = re.fullmatch(r"([A-Za-z]+)(\d{4})", code)
    if not m:
        raise ValueError(f"无法识别的合约代码：{code}")
    prod, ym = m.groups()
    for ex, prods in EXCHANGE.items():
        if prod in prods or prod.upper() in prods or prod.lower() in prods:
            if ex == "CZCE":
                return f"CZCE.{prod.upper()}{ym[1:]}"
            return f"{ex}.{prod.lower() if prod.lower() in prods else prod.upper()}{ym}"
    raise ValueError(f"未知品种 {prod}，请在 EXCHANGE 里补充，或直接写天勤格式（如 CZCE.SR705）")


def _to_frame(klines: pd.DataFrame) -> pd.DataFrame:
    df = klines.dropna(subset=["close"]).copy()
    df["time"] = (
        pd.to_datetime(df["datetime"], unit="ns", utc=True).dt.tz_convert("Asia/Shanghai").dt.tz_localize(None)
    )
    df = df.rename(columns={"close_oi": "hold"})
    return df[["time", "open", "high", "low", "close", "volume", "hold"]].reset_index(drop=True)


def fetch(api: TqApi, tq_symbol: str) -> tuple[dict[str, pd.DataFrame], str]:
    frames = {
        tag: _to_frame(api.get_kline_serial(tq_symbol, DURATION[tag], data_length=DATA_LEN[tag]))
        for tag in DURATION
    }
    q = api.get_quote(tq_symbol)
    oi_chg = q.open_interest - q.pre_open_interest
    quote_line = (
        f"实时 {q.datetime[:19]}  最新 {q.last_price:.0f}  "
        f"今开 {q.open:.0f} 最高 {q.highest:.0f} 最低 {q.lowest:.0f}  "
        f"成交 {q.volume}  持仓 {q.open_interest}（较昨 {oi_chg:+d}）"
    )
    return frames, quote_line


def main() -> None:
    p = argparse.ArgumentParser(description="期货取数（天勤 TqSdk）+ 规则书状态判定")
    p.add_argument("symbols", nargs="*", default=["SR2705", "SA2705"], help="合约代码，如 SR2705 或 CZCE.SR705")
    p.add_argument("--no-save", action="store_true", help="不保存 CSV")
    args = p.parse_args()

    user, pwd = os.environ.get("TQ_USER"), os.environ.get("TQ_PASSWORD")
    if not user or not pwd:
        sys.exit("请先设置环境变量 TQ_USER 和 TQ_PASSWORD（快期账户）")

    api = TqApi(auth=TqAuth(user, pwd))
    failed = []
    try:
        for s in args.symbols:
            try:
                tq_symbol = to_tq_symbol(s)
                frames, quote_line = fetch(api, tq_symbol)
                print_report(
                    f"{s}（{tq_symbol}）" if s != tq_symbol else s,
                    frames["1d"], frames["60m"], frames["5m"],
                    save=not args.no_save,
                    quote_line=quote_line,
                )
            except Exception as e:  # 单个合约失败不影响其它
                failed.append(s)
                print(f"\n{s} 取数失败：{type(e).__name__}: {e}", file=sys.stderr)
    finally:
        api.close()
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
