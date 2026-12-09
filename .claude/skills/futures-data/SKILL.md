---
name: futures-data
description: 国内期货行情取数 + 交易规则书状态判定（日线/1小时/5分钟、MA20、MACD、ATR、摆动点、持仓增减）。用户问某个合约的行情、形态、价格，或能不能入场、做多、做空时使用。
argument-hint: "<合约...> 如 SR2705 SA2705"
---

# 期货取数与规则书判定

数据源是新浪期货 K 线接口，只用系统自带的 `curl` + `awk` 在 Bash 工具里**内联运行**。
这台是企业终端：自写的 `.py` / `.sh` / `.awk` 文件未签名，会被 Airlock 拦截，所以命令始终内联执行，不落成脚本文件。
指标口径已由用户在文华财经核对一致（2026-12-08），修改 `ANA` 里的计算前先和用户确认。

## 步骤

### 1. 确定合约列表
- 用用户给出的合约代码，大小写均可（`SR2705`、`rb2705`），格式为品种 + 4 位年月。
- **主力核对（R-1.2）**：同时加入该品种相邻的下一个合约（例如问 SR2701 就加 SR2705），用持仓对比判断主力是否已切换。

完成标准：列表里每个品种都有至少两个相邻合约。

### 2. 运行取数命令
把下面的命令**原样**放进一次 Bash 调用，只改第一行 `set --` 后面的合约：

```bash
set -- SR2705 SA2705
W=$(mktemp -d /tmp/futdata.XXXXXX)
fetch() { curl -s --max-time 15 "https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20_=/InnerFuturesNewService.$1" \
  | sed '1d' | tr '{' '\n' \
  | sed -n 's/.*"d":"\([^"]*\)","o":"\([^"]*\)","h":"\([^"]*\)","l":"\([^"]*\)","c":"\([^"]*\)","v":"\([^"]*\)","p":"\([^"]*\)".*/\1,\2,\3,\4,\5,\6,\7/p'; }
ANA='
{n++; D[n]=$1; O[n]=$2+0; H[n]=$3+0; L[n]=$4+0; C[n]=$5+0; V[n]=$6; P[n]=$7+0}
END{
 if(n<30){print T ": 数据不足（" n " 根）"; exit}
 a12=2/13; a26=2/27; a9=2/10
 for(i=1;i<=n;i++){
  e12=(i==1)?C[i]:a12*C[i]+(1-a12)*e12; e26=(i==1)?C[i]:a26*C[i]+(1-a26)*e26
  DIF[i]=e12-e26; dea=(i==1)?DIF[i]:a9*DIF[i]+(1-a9)*dea; M[i]=2*(DIF[i]-dea)
  s+=C[i]; if(i>20)s-=C[i-20]; if(i>=20)MA[i]=s/20
  tr=H[i]-L[i]; if(i>1){x=H[i]-C[i-1]; if(x<0)x=-x; if(x>tr)tr=x; x=L[i]-C[i-1]; if(x<0)x=-x; if(x>tr)tr=x}
  TR[i]=tr; ts+=tr; if(i>14)ts-=TR[i-14]; if(i>=14)ATR[i]=ts/14
 }
 if(T=="5分钟"){printf "[5分钟] 最新 %s 收 %d | ATR14 %.1f\n", D[n], C[n], ATR[n]; exit}
 for(i=3;i<=n-2;i++){
  if(L[i]<L[i-1]&&L[i]<L[i-2]&&L[i]<L[i+1]&&L[i]<L[i+2]){nsl++; SL[nsl]=i}
  if(H[i]>H[i-1]&&H[i]>H[i-2]&&H[i]>H[i+1]&&H[i]>H[i+2]){nsh++; SH[nsh]=i}
 }
 k=(T=="日线")?5:8
 printf "\n[%s]\n%-20s %6s %6s %6s %6s %8s %8s %7s %6s %6s\n", T, "时间","开","高","低","收","持仓","增减","MA20","DIF","柱"
 for(i=n-k+1;i<=n;i++) printf "%-20s %6d %6d %6d %6d %8d %+8d %7.1f %6.1f %6.1f\n", D[i],O[i],H[i],L[i],C[i],P[i],P[i]-P[i-1],MA[i],DIF[i],M[i]
 slope=MA[n]-MA[n-3]
 li=0; if(nsl){a=SL[nsl]; li=1; for(i=a+1;i<=n;i++) if(L[i]<L[a]) li=0}
 hi=0; if(nsh){a=SH[nsh]; hi=1; for(i=a+1;i<=n;i++) if(H[i]>H[a]) hi=0}
 above=(C[n]>MA[n])
 st=(above&&(slope>0||li))?"多头":((!above&&(slope<0||hi))?"空头":"震荡")
 printf "状态: %s（收 %d %s MA20 %.1f，MA20 3根斜率 %+.1f，最近摆动低%s、摆动高%s）\n", st, C[n], above?">":"<=", MA[n], slope, li?"未破":"已破", hi?"未破":"已破"
 z=(DIF[n]>0&&M[n]>0)?"零轴上方（只做多）":((DIF[n]<0&&M[n]<0)?"零轴下方（只做空）":"零轴缠绕（震荡）")
 dv=""; if(nsh>=2&&H[SH[nsh]]>H[SH[nsh-1]]&&DIF[SH[nsh]]<DIF[SH[nsh-1]]) dv=dv" ⚠顶背离"
 if(nsl>=2&&L[SL[nsl]]<L[SL[nsl-1]]&&DIF[SL[nsl]]>DIF[SL[nsl-1]]) dv=dv" ⚠底背离"
 printf "MACD: DIF %.1f / 柱 %.1f，%s%s\n", DIF[n], M[n], z, dv
 printf "ATR14 %.1f | 关键位宽度 0.3ATR = %.1f\n", ATR[n], 0.3*ATR[n]
 printf "摆动高:"; for(j=nsh-2;j<=nsh;j++) if(j>0) printf "  %s=%d(%+d)", substr(D[SH[j]],1,16), H[SH[j]], H[SH[j]]-C[n]; print ""
 printf "摆动低:"; for(j=nsl-2;j<=nsl;j++) if(j>0) printf "  %s=%d(%+d)", substr(D[SL[j]],1,16), L[SL[j]], L[SL[j]]-C[n]; print ""
 if(T=="日线") printf "前一日: 高 %d 低 %d\n", H[n-1], L[n-1]
}'
for s in "$@"; do
  fetch "getDailyKLine?symbol=$s" > "$W/${s}_d.csv"
  fetch "getFewMinLine?symbol=$s&type=60" > "$W/${s}_60.csv"
  fetch "getFewMinLine?symbol=$s&type=5" > "$W/${s}_5.csv"
  echo; echo "==================== $s ===================="
  if [ ! -s "$W/${s}_d.csv" ]; then echo "无数据：合约代码错误，或接口被拦/已变化"; continue; fi
  last=$(tail -1 "$W/${s}_d.csv" | cut -d, -f1)
  today=$(awk -F, -v D="$last" '$1>D" 20:00"{if(!o)o=$2; if(!h||$3+0>h)h=$3+0; if(!l||$4+0<l)l=$4+0; c=$5; p=$7} END{if(o) printf "盘中*,%s,%s,%s,%s,0,%s", o,h,l,c,p}' "$W/${s}_60.csv")
  { awk 1 "$W/${s}_d.csv"; [ -n "$today" ] && echo "$today"; } | awk -F, -v T=日线 "$ANA"
  awk -F, -v T=1小时 "$ANA" "$W/${s}_60.csv"
  awk -F, -v T=5分钟 "$ANA" "$W/${s}_5.csv"
done
rm -rf "$W"
```

完成标准：每个合约都输出了日线、1 小时、5 分钟三段。

**某个合约显示「无数据」时**：先用 `curl -s -o /dev/null -w "%{http_code} %{redirect_url}\n" "<该合约的 URL>"` 只看首跳，不加 `-L`。
- 返回 `302` 并跳到 `sp.clmin.top` → 被云枢拦截，加载 `enterprise-access-guard`。
- 返回 `200` 但没有数据 → 合约代码错误或者合约已经下市，请用户确认代码。

### 3. 对照规则书解读
读取项目根目录里**版本号最新**的 `交易规则书_v*.md` 和 `品种池.md`，每个合约逐条判断以下各项，每一项都要写出结论：

1. **品种池（品种池.md 第 2、4 节）**：核心池里的品种可以交易；备选池里的品种写明「备选池，先按品种池第 7 节升级才能做」；不在这两个池里的写明「池外，不做」。后面几项判断只作参考。板块归属以品种池第 3 节为准。**资金**：按品种池第 2.1 节的「可做（趋势单 / 短线单）」判断，按这一单的类型写明当前权益能不能做、最多几手。
2. **主力（R-1.2）**：对比相邻合约的持仓和持仓增减，判断主力在哪个合约、是否正在移仓。如果进入交割月前一个月，旧合约不开新仓。
3. **日线 / 1 小时状态（R-3.1 / R-3.2）**：直接用输出里的「状态」。
4. **MACD 过滤（R-3.3）**：以 1 小时为准。出现背离时提示预警。
5. **方向许可（R-3.4）**：查日线 × 1 小时的组合，写明允许做哪种单子（趋势单或短线单）、仓位多少，或者不做。
6. **关键位（R-4）**：列出现价上下最近的关键位、关键位区域宽度，以及现价是否在关键位区域内。
7. **持仓含义**：增仓还是减仓，是否属于移仓。

完成标准：上面 7 项每项都有结论。最后给一句总结，并注明「仅为规则书状态判断，不构成投资建议」。

## 数据说明
- `盘中*`：日线接口在收盘后才会更新当天的日线。脚本用当前交易日（含前一晚夜盘）的 1 小时 K 线合成一根当天日线，这根日线的成交量记为 0。
- 1 小时 K 线的时间是**结束时间**（10:00、11:15、14:15、15:00、22:00、23:00），最后一根可能还没走完。由这根 K 线确认的摆动点，要标注「待确认」。
- 新浪 1 小时成交量偶尔偏小、不可靠，不要用它做判断。持仓量可以用。
- 新浪实时报价接口 `hq.sinajs.cn` 会返回 403（防盗链），不要用。K 线接口已经够用。
- 新浪接口不是官方的，可能延迟或者改版。如果输出明显异常，请用户在文华里核对。
