"""Read-only market snapshots. Private watch items use the existing owner namespace."""

import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from threading import Lock

import httpx

from .markets import DATA, Feeds, check, cn_series, save
from .screen import periods

CN_TIME = timezone(timedelta(hours=8))
INDEX = {
    "000001.SH": "上证指数",
    "399001.SZ": "深证成指",
    "399006.SZ": "创业板指",
    "000688.SH": "科创50",
    "000300.SH": "沪深300",
    "000016.SH": "上证50",
    "000905.SH": "中证500",
    "000852.SH": "中证1000",
    "399673.SZ": "创业板50",
    "000698.SH": "科创100",
    "000510.SH": "中证A500",
}
FUNDS = {
    "510300.SH": "沪深300ETF",
    "510050.SH": "上证50ETF",
    "510500.SH": "中证500ETF",
    "512100.SH": "中证1000ETF",
    "588000.SH": "科创50ETF",
}
STATE = [
    "中央汇金投资有限责任公司",
    "中央汇金资产管理有限责任公司",
    "中国证券金融股份有限公司",
]
LOCKS = [Lock() for _ in range(64)]
CACHE_ERRORS = (
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    ArithmeticError,
    httpx.HTTPError,
    OSError,
)


def number(v):
    if v is None or v in ("", "-", "--"):
        return None
    x = float(v)
    return x if math.isfinite(x) else None


def symbol(code):
    check(code)
    return code[-2:].lower() + code[:6]


def secid(code):
    check(code)
    return ("1." if code.endswith(".SH") else "0.") + code[:6]


def fetch(url, params, raw=False, headers=None):
    for attempt in range(3):
        try:
            r = httpx.get(url, params=params, headers=headers, timeout=8)
            r.raise_for_status()
            return r.content.decode("gb18030") if raw else r.json()
        except (ValueError, httpx.HTTPError):
            if attempt == 2:
                raise
            time.sleep(0.35 * (attempt + 1))


def parse_quote(raw):
    result = {}
    for row in raw.splitlines():
        a = row.split("~")
        if len(a) < 40 or not re.fullmatch(r'v_(sh|sz|bj)\d{6}="\d+', a[0]):
            continue
        code = a[2] + "." + a[0][2:4].upper()
        if a[0][4:10] != a[2] or not a[30][:14].isdigit():
            continue
        stamp = datetime.strptime(a[30][:14], "%Y%m%d%H%M%S")
        result[code] = dict(
            name=a[1],
            code=code,
            stamp=str(stamp),
            **{
                k: number(a[i])
                for k, i in dict(
                    price=3,
                    previous=4,
                    open=5,
                    volume=6,
                    change=32,
                    high=33,
                    low=34,
                    amount=37,
                    turn=38,
                    pe=39,
                ).items()
            },
        )
    if not result:
        raise ValueError("报价为空")
    return result


def parse_bars(data, code, intraday=False):
    if data["code"] != code[:6] or str(data["market"]) != secid(code)[0]:
        raise ValueError("证券不匹配")
    result = {}
    for line in data["trends" if intraday else "klines"]:
        a = line.split(",")
        stamp = int(
            datetime.fromisoformat(a[0]).replace(tzinfo=CN_TIME).timestamp() * 1000
        )
        o, c, h, low, v, t = map(number, a[1:7])
        if (
            None in (o, c, h, low, v)
            or min(low, v) < 0
            or not low <= min(o, c) <= max(o, c) <= h
        ):
            continue
        bar = dict(
            timestamp=stamp, open=o, close=c, high=h, low=low, volume=v, turnover=t
        )
        if stamp in result and result[stamp] != bar:
            raise ValueError("行情时间重复且报价冲突")
        result[stamp] = bar
    if not result:
        raise ValueError("缺行情")
    return [result[k] for k in sorted(result)]


def report(name, where, sort, fields="ALL", size=500, all_pages=False):
    rows = []
    for page in range(1, 101):
        out = fetch(
            DATA,
            dict(
                reportName=name,
                columns=fields,
                filter=where,
                sortColumns=sort,
                sortTypes=",".join(["-1"] * len(sort.split(","))),
                pageSize=size,
                pageNumber=page,
            ),
        )
        result = out["result"]
        if not result:
            raise ValueError("缺披露")
        rows.extend(result["data"])
        if not all_pages or page >= result["pages"]:
            if all_pages and len(rows) != result["count"]:
                raise ValueError("分页不完整")
            return rows
        time.sleep(0.15)
    raise ValueError("分页超限")


def universe(end):
    fields = "SECUCODE,SECURITY_NAME_ABBR,NOTICE_DATE,REPORTDATE,BOARD_NAME,YSTZ,SJLTZ,WEIGHTAVG_ROE,MGJYXJJE,PARENT_NETPROFIT,TOTAL_OPERATE_INCOME"
    rows = report(
        "RPT_LICO_FN_CPD",
        f"(REPORTDATE='{end}')(SECURITY_TYPE_CODE=\"058001001\")",
        "SECUCODE",
        fields,
        all_pages=True,
    )
    out = {}
    for r in rows:
        code = r["SECUCODE"]
        if not re.fullmatch(r"\d{6}\.(SZ|SH|BJ)", code):
            continue
        if code in out or r["REPORTDATE"][:10] != end:
            raise ValueError("重复或错期")
        out[code] = [
            code,
            r["SECURITY_NAME_ABBR"],
            r["BOARD_NAME"] or "未分类",
            r["NOTICE_DATE"][:10],
            *[
                number(r[k])
                for k in (
                    "YSTZ",
                    "SJLTZ",
                    "WEIGHTAVG_ROE",
                    "MGJYXJJE",
                    "PARENT_NETPROFIT",
                    "TOTAL_OPERATE_INCOME",
                )
            ],
        ]
    if not out:
        raise ValueError("无匹配公司")
    return list(out.values())


def boards(kind):
    rows = []
    for page in range(1, 16):
        data = fetch(
            "https://push2.eastmoney.com/api/qt/clist/get",
            dict(
                pn=page,
                pz=100,
                fs="m:90 t:" + kind,
                fields="f12,f14,f3,f62,f104,f105,f124",
            ),
        )["data"]
        for r in data["diff"].values():
            pct = number(r["f3"])
            if pct is not None:
                rows.append(
                    [
                        r["f14"],
                        pct / 100,
                        number(r["f62"]),
                        r["f104"],
                        r["f105"],
                        str(datetime.fromtimestamp(r["f124"], CN_TIME))[:16],
                    ]
                )
        if page * 100 >= data["total"]:
            break
    if not rows:
        raise ValueError("板块暂无")
    return sorted(rows, key=lambda x: -x[1])


def alternative(primary, backup):
    try:
        return primary()
    except CACHE_ERRORS:
        return backup()


def fallback_bars(code, period, adjust):
    sym = symbol(code)
    base = "https://web.ifzq.gtimg.cn/appstock/app/"
    lines = []
    if period in ("today", "five"):
        days = fetch(base + "day/query", dict(code=sym))["data"][sym]["data"]
        for day in days[: 1 if period == "today" else 5]:
            vol = amt = 0
            for item in day["data"]:
                hm, p, v, t = item.split()[:4]
                stamp = datetime.strptime(day["date"] + hm, "%Y%m%d%H%M").isoformat()
                lines.append(
                    ",".join(
                        [stamp, p, p, p, p, str(float(v) - vol), str(float(t) - amt)]
                    )
                )
                vol, amt = float(v), float(t)
    elif period in ("101", "102", "103"):
        scale = {"101": "day", "102": "week", "103": "month"}[period]
        mode = {"0": "", "1": "qfq", "2": "hfq"}[adjust]
        data = fetch(base + "fqkline/get", dict(param=f"{sym},{scale},,,360,{mode}"))[
            "data"
        ][sym]
        for row in data[mode + scale]:
            lines.append(",".join(map(str, row[:6])) + ",-")
    else:
        if adjust != "0":
            raise ValueError("备用分钟行情不支持复权")
        key = "m" + period
        data = fetch(
            "https://ifzq.gtimg.cn/appstock/app/kline/mkline",
            dict(param=f"{sym},{key},,240"),
        )["data"][sym]
        for row in data[key]:
            stamp = datetime.strptime(row[0], "%Y%m%d%H%M").isoformat()
            lines.append(stamp + "," + ",".join(map(str, row[1:6])) + ",-")
    return parse_bars(dict(code=code[:6], market=secid(code)[0], klines=lines), code)


def fallback_boards(kind):
    raw = fetch(
        "https://vip.stock.finance.sina.com.cn/q/view/newFLJK.php",
        {"param": "industry" if kind == "2" else "class"},
        True,
    )
    rows = []
    for line in json.loads(raw[raw.index("{") : raw.rindex("}") + 1]).values():
        a = line.split(",")
        if number(a[5]) is not None:
            rows.append(
                [
                    a[1],
                    number(a[5]),
                    None,
                    None,
                    None,
                    "新浪快照 · 未提供行情时间",
                    number(a[7]),
                    int(a[2]),
                ]
            )
    if not rows:
        raise ValueError("缺板块")
    return sorted(rows, key=lambda x: -x[1])


def fallback_flow(code):
    data = fetch(
        "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssi_ssfx_flzjtj",
        dict(daima=symbol(code), num=1, page=1),
    )
    return {
        "name": str(data["name"]),
        "net": number(data["netamount"]),
        "fetched": datetime.now(CN_TIME).isoformat(timespec="minutes"),
    }


class Desk:
    def __init__(self, root):
        self.hithink_key = None
        self.feed = Feeds(root)
        self.root = self.feed.root / "desk"
        self.notes = []

    def cached(self, key, ttl, load):
        path = self.root / (key + ".json")
        with LOCKS[hash(path) % len(LOCKS)]:
            old = None
            if path.exists():
                old = json.loads(path.read_text(encoding="utf8"))
                if time.time() - path.stat().st_mtime < ttl:
                    return old
            try:
                data = load()
                save(path, data)
                return data
            except CACHE_ERRORS:
                if old is None:
                    raise
                self.notes.append(
                    f"{key} 刷新失败，使用 {datetime.fromtimestamp(path.stat().st_mtime, CN_TIME):%m-%d %H:%M} 缓存"
                )
                return old

    def bars(self, code, period="101", adjust="0"):
        if period not in (
            "1",
            "5",
            "15",
            "30",
            "60",
            "101",
            "102",
            "103",
            "today",
            "five",
        ) or adjust not in ("0", "1", "2"):
            raise ValueError("周期无效")
        intra = period in ("today", "five")
        if intra or code in INDEX:
            adjust = "0"

        def load():
            url = (
                "https://push2.eastmoney.com/api/qt/stock/trends2/get"
                if intra
                else "https://push2his.eastmoney.com/api/qt/stock/kline/get"
            )
            opts = (
                dict(ndays=1 if period == "today" else 5)
                if intra
                else dict(klt=period, fqt=adjust, end=20500101, lmt=360)
            )
            data = fetch(
                url,
                dict(
                    secid=secid(code),
                    fields1="f1,f2,f3,f4,f5",
                    fields2="f51,f52,f53,f54,f55,f56,f57,f58",
                    **opts,
                ),
            )["data"]
            return parse_bars(data, code, intra)

        return self.cached(
            f"bars-{code}-{period}-{adjust}",
            60,
            lambda: alternative(load, lambda: fallback_bars(code, period, adjust)),
        )

    def quote(self, code):
        sym = symbol(code)
        return self.cached(
            "quote-" + code,
            30,
            lambda: parse_quote(fetch("https://qt.gtimg.cn/q=" + sym, {}, True))[code],
        )

    def overview(self, code):
        quote = self.quote(code)
        try:
            quote["line"] = [v["close"] for v in self.bars(code)[-30:]]
        except CACHE_ERRORS:
            self.notes.append(code + " 暂无趋势")
        return quote

    def many(self, items, fn):
        def one(item):
            try:
                return fn(item)
            except CACHE_ERRORS:
                self.notes.append(item + " 暂不可用")

        with ThreadPoolExecutor(max_workers=4) as pool:
            return [v for v in pool.map(one, items) if v is not None]

    def pool(self, end):
        if end not in periods(datetime.now(CN_TIME).date()):
            raise ValueError("报告期错误")
        return self.cached("pool-" + end, 21600, lambda: universe(end))

    def etfs(self):
        snapshots = []
        for i in range(1, 21):
            day = datetime.now(CN_TIME).date() - timedelta(days=i)
            if day.weekday() > 4:
                continue
            key = day.isoformat()
            rows = self.cached("sse-" + key, 43200, lambda: fund_scale(key))
            if rows:
                snapshots.append((key, rows))
            if len(snapshots) == 2:
                break
        if len(snapshots) < 2:
            raise ValueError("ETF 份额不足")
        (latest, rows), (base, old) = snapshots
        return {
            "latest": latest,
            "base": base,
            "rows": [
                [c, *r, r[1] - old[c][1]]
                for c, r in rows.items()
                if c in old and r[1] is not None and old[c][1] is not None
            ],
        }

    def holders(self, code, end):
        where = (
            f'(SECUCODE="{code}")'
            if code
            else (
                '(HOLDER_NAME in ("' + '","'.join(STATE) + '"))' + f"(END_DATE='{end}')"
            )
        )
        fields = "SECUCODE,SECURITY_NAME_ABBR,HOLDER_NAME,HOLD_NUM,FREE_HOLDNUM_RATIO,HOLD_NUM_CHANGE,END_DATE,UPDATE_DATE,HOLDER_RANK"

        def load():
            rows = report(
                "RPT_F10_EH_FREEHOLDERS",
                where,
                "END_DATE,SECUCODE,HOLDER_RANK",
                fields,
                size=40 if code else 500,
                all_pages=not code,
            )
            return [
                [
                    r["SECUCODE"],
                    r["SECURITY_NAME_ABBR"],
                    r["HOLDER_NAME"],
                    number(r["HOLD_NUM"]),
                    number(r["FREE_HOLDNUM_RATIO"]),
                    r["HOLD_NUM_CHANGE"],
                    r["END_DATE"][:10],
                    (r["UPDATE_DATE"] or "")[:10],
                ]
                for r in rows
                if (
                    code
                    and r["SECUCODE"] == code
                    or not code
                    and r["HOLDER_NAME"] in STATE
                    and r["END_DATE"][:10] == end
                )
            ]

        return self.cached("hold-" + (code or end), 21600, load)

    def events(self, code):
        return sorted(self.feed.news(code).values(), reverse=True)[:25]

    def company(self, code):
        data = self.feed.company(code)
        result = []
        for annual in (False, True):
            series = cn_series(code, data, annual)
            from .dashboard import dashboard

            result.append(
                dashboard(
                    {code: series}, {code: self.feed.stocks()[code][0]}, annual, 0, True
                )
            )
        return result

    def flow(self, code):
        def load():
            data = fetch(
                "https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get",
                dict(
                    secid=secid(code),
                    fields1="f1,f2,f3",
                    fields2="f51,f52,f53,f54,f55,f56",
                    lmt=20,
                ),
            )["data"]
            if data["code"] != code[:6]:
                raise ValueError("代码错误")
            return [
                [a[0], *map(number, a[1:])]
                for a in [r.split(",") for r in reversed(data["klines"])]
            ]

        return self.cached(
            "flow-" + code, 600, lambda: alternative(load, lambda: fallback_flow(code))
        )

    def watch(self, user):
        p = self.feed.personal(user, "desk")
        return json.loads(p.read_text(encoding="utf8")) if p.exists() else []

    def route(self, user, request):
        if not user or not isinstance(request, dict):
            raise ValueError("请先登录")
        cmd = request.get("task")
        if cmd == "homeDigest":
            from .digest import digest

            return digest(self, user)
        if cmd == "minuteRows":
            from .intraday import batch

            return batch(self, request)
        code = request.get("code", "")
        ends = periods(datetime.now(CN_TIME).date())
        end = request.get("end") or default_end()
        if end not in ends:
            raise ValueError("选择已结束报告期")
        if self.hithink_key:
            from .ths_research import TASKS, view

            if cmd in TASKS:
                result = view(self, cmd, request)
                if result is not None:
                    return result
        if cmd in ("radar", "etfk"):
            from .radar import radar, candles

            return radar(self) if cmd == "radar" else candles(self, code)
        if cmd == "pulse":
            from .pulse import pulse

            return pulse(self, request=request)
        if cmd == "home":
            return dict(
                indices=self.many(list(INDEX)[:4], self.overview),
                ends=ends,
                end=end,
                watch=self.watch(user),
            )
        if cmd == "search":
            q = request.get("q", "").strip().lower()[:32]
            if not q:
                return []
            choices = {
                **{k: (v, "") for k, v in {**INDEX, **FUNDS}.items()},
                **self.feed.stocks(),
            }
            return [
                [c, n]
                for c, (n, p) in choices.items()
                if q in (c + n + (p or "")).lower()
            ][:24]
        if cmd == "indices":
            return self.many(list(INDEX), self.overview)
        if cmd == "watch":
            return self.many(self.watch(user), self.overview)
        if cmd == "compare":
            from .dashboard import dashboard

            codes = list(dict.fromkeys(request.get("codes", "").split(",")))
            directory = self.feed.stocks()
            if not 2 <= len(codes) <= 4 or any(c not in directory for c in codes):
                raise ValueError("只能比较 2 到 4 家公司")
            rows = {c: cn_series(c, self.feed.company(c), False) for c in codes}
            from .financial_review import banners

            return banners(self, {c: directory[c][0] for c in codes}) + dashboard(
                rows, {c: directory[c][0] for c in codes}, False, 0, True
            )
        if cmd == "health":

            def risk(c):
                data = self.feed.company(c)
                end = max(data)
                base = data.get(str(int(end[:4]) - 1) + end[4:])
                metrics = list(map(number, data[end][2]))
                rev, profit, cash = metrics[:3]
                flags = []
                if profit is not None and profit > 0 and cash is not None and cash < 0:
                    flags.append("盈利但经营现金净流出")
                if profit is not None and profit < 0:
                    flags.append("累计亏损")
                if base:
                    r, p = map(number, base[2][:2])
                    if None not in (r, p, rev, profit) and rev > r and profit < p:
                        flags.append("增收但利润下滑")
                return [
                    c,
                    self.feed.stocks()[c][0],
                    end,
                    "、".join(flags) or "未触发已设规则，仍需核对缺项与原文",
                ]

            return self.many(
                [c for c in self.watch(user) if c not in INDEX and c not in FUNDS], risk
            )
        if cmd == "alerts":

            def alerts(c):
                return [[c, *r] for r in self.events(c) if r[1] != "其他"][:6]

            return sorted(
                [
                    r
                    for items in self.many(
                        [
                            c
                            for c in self.watch(user)
                            if c not in INDEX and c not in FUNDS
                        ],
                        alerts,
                    )
                    for r in items
                ],
                key=lambda r: r[1],
                reverse=True,
            )
        if cmd == "screen":
            return self.pool(end)
        if cmd == "national":
            return self.holders("", end)
        if cmd == "etf":
            return self.etfs()
        if cmd in ("industry", "concept"):
            kind = "2" if cmd == "industry" else "3"
            return self.cached(
                cmd,
                600,
                lambda: alternative(
                    lambda: boards(kind), lambda: fallback_boards(kind)
                ),
            )
        if cmd == "billboard":
            fields = (
                "SECUCODE,SECURITY_NAME_ABBR,TRADE_DATE,BILLBOARD_NET_AMT,EXPLANATION"
            )
            return self.cached(
                cmd,
                3600,
                lambda: [
                    [
                        r["SECUCODE"],
                        r["SECURITY_NAME_ABBR"],
                        r["TRADE_DATE"][:10],
                        number(r["BILLBOARD_NET_AMT"]),
                        r["EXPLANATION"],
                    ]
                    for r in report(
                        "RPT_DAILYBILLBOARD_DETAILSNEW",
                        "",
                        "TRADE_DATE",
                        fields,
                        size=100,
                    )
                ],
            )
        check(code)
        if code not in INDEX and code not in FUNDS and code not in self.feed.stocks():
            raise ValueError("无效证券")
        if cmd == "star":
            path = self.feed.personal(user, "desk")
            with LOCKS[hash(path) % len(LOCKS)]:
                watch = self.watch(user)
                if code in watch:
                    watch.remove(code)
                elif len(watch) < 30:
                    watch.append(code)
                else:
                    raise ValueError("关注上限")
                save(path, watch)
            return watch
        if cmd == "chart":
            result = None
            if self.hithink_key:
                from .hithink import chart

                result = chart(
                    self,
                    self.hithink_key,
                    code,
                    request.get("period", "101"),
                    request.get("adjust", "0"),
                )
            if result is None:
                result = dict(
                    quote=self.quote(code),
                    bars=self.bars(
                        code, request.get("period", "101"), request.get("adjust", "0")
                    ),
                    stock=code not in INDEX and code not in FUNDS,
                )
            if request.get("period") == "today" and result["stock"] and result["bars"]:
                from .intraday import minute

                stamp = result["bars"][-1]["timestamp"]
                day = datetime.fromtimestamp(stamp / 1000, CN_TIME).date().isoformat()
                if not str(result["quote"].get("stamp", "")).startswith(day):
                    try:
                        previous = minute(code, day)["prev"]
                    except CACHE_ERRORS:
                        self.notes.append("缺少分时对应交易日的昨收，暂不显示涨幅。")
                    else:
                        result["quote"] = dict(result["quote"], minutePrev=previous)
            return result
        if code in INDEX or code in FUNDS:
            raise ValueError("仅个股")
        if cmd == "events":
            return self.events(code)
        if cmd in ("review", "reportV5"):
            from .financial_review import review, render, company_report

            name = self.feed.stocks()[code][0]
            result = review(self, code)
            return dict(
                html=render(result, name),
                summary=result["label"],
                report=company_report(self, code, name, result)
                if cmd == "reportV5"
                else "",
            )
        if cmd == "stockBrief":
            from .brief import describe

            check(code)
            lines, url = describe(
                code, self.feed.stocks()[code][0], self.feed.company(code)
            )
            from .financial_review import review, render

            try:
                warning = render(review(self, code), self.feed.stocks()[code][0])
            except CACHE_ERRORS:
                warning = "⚠ 数据不足，财务检查暂不可用"
            return dict(lines=lines, url=url, warning=warning)
        if cmd == "financial":
            return self.company(code)
        if cmd == "holders":
            return self.holders(code, end)
        if cmd == "flow":
            return self.flow(code)
        raise ValueError("未知工具")


def default_end():
    now = datetime.now(CN_TIME).date()
    return next(
        v
        for v in periods(now)
        if (now - date.fromisoformat(v)).days
        > (120 if v.endswith("12-31") else 62 if v.endswith("06-30") else 31)
    )


def fund_scale(day):
    data = fetch(
        "https://query.sse.com.cn/commonQuery.do",
        {
            "isPagination": "true",
            "pageHelp.pageSize": "10000",
            "pageHelp.pageNo": "1",
            "pageHelp.beginPage": "1",
            "pageHelp.cacheSize": "1",
            "pageHelp.endPage": "1",
            "sqlId": "COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L",
            "STAT_DATE": day,
        },
        headers={"Referer": "https://www.sse.com.cn/"},
    )
    return {
        r["SEC_CODE"] + ".SH": [r["SEC_NAME"], number(r["TOT_VOL"])]
        for r in data["result"]
        if r["STAT_DATE"][:10] == day and r.get("TOT_VOL") is not None
    }
