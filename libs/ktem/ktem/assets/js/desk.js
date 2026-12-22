function marketDesk() {
  const root = document.querySelector("#ko-desk-root");
  if (!root || root.children.length) return;
  const $ = (s) => root.querySelector(s),
    esc = (v) =>
      String(v ?? "—").replace(
        /[&<>"']/g,
        (c) =>
          ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#39;",
          })[c],
      );
  const num = (v, n = 2) =>
    v == null
      ? "—"
      : Number(v).toLocaleString("zh-CN", {
          maximumFractionDigits: n,
          minimumFractionDigits: n,
        });
  const pct = (v) =>
    v == null ? "—" : (v > 0 ? "+" : "") + num(Object.is(v, -0) ? 0 : v) + "%";
  const color = (v) => (v > 0 ? "up" : v < 0 ? "down" : "");
  const btn = (t, a, k = "", cls = "") =>
    `<button type="button" data-do="${a}" data-key="${esc(k)}" class="${cls}">${esc(t)}</button>`;
  const sel = (id, opts, val) =>
    `<select id="${id}" aria-label="${esc(id)}">${opts
      .map((o) => {
        const [v, t] = Array.isArray(o) ? o : [o, o];
        return (
          '<option value="' +
          esc(v) +
          '" ' +
          (v == val ? "selected" : "") +
          ">" +
          esc(t) +
          "</option>"
        );
      })
      .join("")}</select>`;
  const tabs = {
    home: "市场概览",
    watch: "我的关注",
    screen: "发现公司",
    industry: "板块热度",
    national: "资金与机构",
    lab: "策略实验室",
  };
  root.innerHTML = `<header><div><small>KNOWLEDGEOPS　/　沪深北</small><h2>市场概览</h2></div><form><input id="desk-search" autocomplete="off" maxlength="32" placeholder="搜公司、拼音、代码或指数" aria-label="搜索证券"><button>搜索</button></form></header>
 <nav>${Object.entries(tabs)
   .map(([k, t]) => btn(t, k))
   .join("")}${btn("↻ 更新", "reload")}</nav>
 <aside role="status"></aside><main></main><footer>行情来自同花顺、腾讯财经、东方财富及新浪财经，可能延迟。指数与个股以各自时间为准。财报来自东方财富，ETF 份额来自上交所。仅作研究参考。</footer>`;
  const main = $("main"),
    note = $("aside");
  let serial = 0,
    pending = {},
    page = "home",
    code = "",
    end = "",
    ends = [],
    watch = [],
    chart,
    period = "101",
    adjust = "0",
    indicator = "MACD",
    ma = "MA",
    bars = [],
    pool = [],
    category = "all",
    limit = 40,
    filter = "",
    lastQuote,
    stock,
    sub = "chart",
    lastData;
  let compare = [],
    params = {};
  window.koDeskReset = () => {
    pending = {};
    $("#v5-dialog")?.remove();
    watch = [];
    compare = [];
    pool = [];
    lastData = null;
    bars = [];
    lastQuote = null;
    code = "";
    dispose();
    main.innerHTML = "";
    $("#desk-search").value = "";
    note.textContent = "";
    labData = labConfig = null;try{sessionStorage.removeItem("ko-lab-last")}catch{}
    if (visible()) go("home");
  };
  function explain() {
    for (const card of root.querySelectorAll(".ko-company")) {
      const kpis = [...card.querySelectorAll(".ko-kpi")];
      const questions = [
        "公司卖了多少钱？",
        "股东应占利润有多少？",
        "经营带来多少现金？",
      ];
      kpis.forEach((el, i) => {
        const span = el.querySelector("span");
        if (span) span.textContent = questions[i] + " / " + span.textContent;
      });
      const figures = kpis.map((k) =>
        k.querySelector("b")?.title.replaceAll(",", ""),
      );
      if (figures.some((n) => !n)) continue;
      const [sales, earn, cash] = figures.map(Number);
      const intro = document.createElement("p");
      intro.className = "ko-tip";
      intro.textContent =
        (earn > 0 ? "本期盈利" : earn < 0 ? "本期亏损" : "本期归母净利润为零") +
        "，经营现金" +
        (cash < 0 ? "净流出" : cash > 0 ? "净流入" : "净额为零") +
        "。" +
        (earn > 0 && cash < 0
          ? "建议查应收账款、存货和付款时间。"
          : sales > 0
            ? "每 100 元营收对应归母净利润约 " +
              num((earn * 100) / sales) +
              " 元。"
            : "营收非正，不计算利润率。");
      kpis[0].before(intro);
    }
  }
  function simpleRules() {
    const q = $("#plain").value.trim();
    const match = q.match(
      /^(.*?)的?(营收和利润都增长|营收利润双增|盈利但现金流为负|现金流为正且盈利|高ROE|高roe)(的公司|的企业)?$/,
    );
    if (!match) {
      note.textContent = "暂时只识别示例句式。可以直接点下方条件，避免误筛。";
      return;
    }
    category = match[2].includes("为负")
      ? "risk"
      : match[2].includes("为正")
        ? "cash"
        : match[2].includes("高")
          ? "roe"
          : "growth";
    filter = match[1]
      .replace(/^(帮我找|查找|找出|找)/, "")
      .replace(/行业$/, "");
    $("#row-filter").value = filter;
    limit = 40;
    note.textContent = "已识别条件，见高亮按钮和搜索框。";
    screen();
  }
  try {
    params = JSON.parse(localStorage.getItem("ko-indicators") || "{}") || {};
    if (typeof params !== "object" || Array.isArray(params)) params = {};
    for (const [name, values] of Object.entries(params)) {
      if (
        !Array.isArray(values) ||
        values.length > 6 ||
        !values.length ||
        values.some((v) => !Number.isInteger(v) || v < 1 || v > 250)
      )
        delete params[name];
    }
  } catch {}
  const ask = (t) => {
    window.koOpenAssistant?.();
    const input = document.querySelector("#chat-input textarea");
    if (input && !input.value.includes(t)) {
      input.value += (input.value ? "\n" : "") + t;
      input.dispatchEvent(new Event("input", { bubbles: true }));
    }
  };
  function dispose() {
    if (chart) {
      klinecharts.dispose(chart);
      chart = null;
    }
  }
  function bridge(task, values = {}) {
    const id = ++serial;
    pending = { id, task, values };
    note.textContent = "正在读取数据…";
    const input = document.querySelector(
      "#desk-bridge textarea,#desk-bridge input",
    );
    input.value = JSON.stringify({
      task: task === "homeWatch" ? "watch" : task === "tick" ? "chart" : task,
      id,
      ...values,
    });
    input.dispatchEvent(new Event("input", { bubbles: true }));
    setTimeout(() => {
      if (pending.id === id)
        document.querySelector("#desk-bridge button").click();
    }, 40);
    setTimeout(
      () => {
        if (pending.id === id) {
          if(task==="homeDigest"&&$("#home-digest"))$("#home-digest").textContent="市场摘要暂时不可用，可点更新重试。";
          if(task==="labDraft"&&$("#draft-status"))$("#draft-status").textContent="模型请求超时，请核对配置后重试。";
          pending = {};
          note.textContent = "连接超时，点击更新重试。";
        }
      },
      ["labReplay", "labPortfolio","labBatch","reportV5","pulse"].includes(task) ? 240000 : task==="radar"?190000:60000,
    );
  }
  function go(task, values = {}) {
    if(task==="pulse"&&!values.region)try{values=JSON.parse(localStorage.getItem("ko-pulse-selection"))||{}}catch{}
    page = task;
    limit = 40;
    filter = "";
    if (task === "chart") {
      code = values.code || code;
      sub = "chart";
      values = { code, period, adjust };
    }
    if (["screen", "national"].includes(task)) values.end = end;
    dispose();
    main.innerHTML = "";
    $("h2").textContent =
      tabs[task] ||
      {
        chart: "证券详情",
        search: "搜索结果",
        concept: "概念热度",limits:"涨停池",ladder:"连板天梯",calendar:"交易日历",members:"板块成分股",
        indices: "主要指数",
        pulse: "「国家队」资金观察",radar:"机构 ETF 持仓",
        etf: "ETF 份额",
        billboard: "龙虎榜",
        alerts: "关注动态",
        health: "关注公司风险检查",
        compare: "同季业绩对比",
      }[task] ||
      "市场研究";
    root
      .querySelectorAll("nav button")
      .forEach((b) =>
        b.classList.toggle(
          "active",
          b.dataset.do ===
            (["pulse", "radar", "etf", "billboard"].includes(task) ? "national" : ["members","limits","ladder","calendar","concept"].includes(task)?"industry":task),
        ),
      );
    bridge(task, values);
  }
  function spark(q) {
    if (!q.line?.length) return "<small>暂无趋势</small>";
    const low = Math.min(...q.line),
      range = Math.max(...q.line) - low || 1;
    return `<svg viewBox="0 0 170 40" aria-hidden="true"><polyline points="${q.line.map((v, i) => [(i * 168) / (q.line.length - 1 || 1) + 1, 37 - (34 * (v - low)) / range].join(",")).join(" ")}" fill="none" stroke="currentColor" stroke-width="2"/></svg>`;
  }
  function cards(rows) {
    return (
      '<div class="quotes">' +
      rows
        .map(
          (q) =>
            `<button data-do="detail" data-key="${esc(q.code)}"><strong>${esc(q.name)}</strong><small>${esc(q.stamp.slice(0, 16))}</small><div class="${color(q.change)}"><b>${num(q.price)}</b>　${pct(q.change)}${spark(q)}</div><small>近 30 日 K → ${watch.includes(q.code)?" · 点开查风险":""}</small></button>`,
        )
        .join("") +
      "</div>"
    );
  }
  function table(head, rows) {
    return (
      '<div class="grid-scroll"><table><thead><tr>' +
      head
        .split("|")
        .map((h) => "<th>" + esc(h) + "</th>")
        .join("") +
      "</tr></thead><tbody>" +
      rows
        .map(
          (r) => "<tr>" + r.map((v) => "<td>" + v + "</td>").join("") + "</tr>",
        )
        .join("") +
      "</tbody></table></div>" +
      (rows.length ? "" : "<p>没有匹配记录。请换个条件或报告期。</p>")
    );
  }
  const link = (c, n) => btn(n + " · " + c, "detail", c, "link")+(/^(00|30|60|68|92|43|83|87)\d{4}\./.test(c)&&!c.endsWith(".TI")&&!/^00.*\.SH$/.test(c)?btn("⚠ 核查","review",c,"link"):"");
  const financeTabs = () =>
    btn("机构 ETF 持仓","radar","",page==="radar"?"active":"")+btn("个股持仓", "national", "", page === "national" ? "active" : "") +
    btn("「国家队」资金观察", "pulse", "", page === "pulse" ? "active" : "") +
    btn("ETF 份额", "etf", "", page === "etf" ? "active" : "") +
    btn("龙虎榜", "billboard", "", page === "billboard" ? "active" : "");
  const periodPicker = () => sel("report-end", ends, end);
  const searchBox = () =>
    '<input id="row-filter" placeholder="按名称、代码或行业查找" maxlength="40">';
  const read = (rows, fn) => {
    const all = rows.filter((r) =>
      r.join(" ").toLowerCase().includes(filter.toLowerCase()),
    );
    return (
      fn(all.slice(0, limit)) +
      "<p>共 " +
      all.length +
      " 条　" +
      (all.length > limit ? btn("更多", "more") : "") +
      "</p>"
    );
  };
  let screenPage=0,screenTimer;
  function screen(keep=false) {
    if(!keep)screenPage=0;
    clearTimeout(screenTimer);
    const rules = {
      growth: ["营收和利润都增长", (r) => r[4] > 0 && r[5] > 0 && r[8] > 0],
      cash: ["赚钱且现金流为正", (r) => r[8] > 0 && r[7] > 0],
      roe: ["加权 ROE ≥ 10%", (r) => r[6] >= 10],
      risk: ["盈利但现金净流出", (r) => r[8] > 0 && r[7] != null && r[7] < 0],
      all: ["全部披露", () => true],
    };
    const selected = rules[category] || rules.all;
    const rows = pool.filter(selected[1]).filter((r) =>
      ["sales", "earn", "roe"].every((v, i) => {
        const min = $("#min-" + v).value;
        return min === "" || (r[i + 4] != null && r[i + 4] >= Number(min));
      }),
    );
    const field = Number($("#sortby").value);
    rows.sort((a, b) => (b[field] ?? -Infinity) - (a[field] ?? -Infinity));
    $("#compare-list").innerHTML =
      "已选 " +
      compare.map((c) => btn(c + " ×", "pick", c)).join(" ") +
      (compare.length >= 2
        ? btn("开始对比", "compare")
        : " · 选择 2 到 4 家可比较单季业绩");
    const list=rows.filter(r=>r.join(" ").toLowerCase().includes(filter.toLowerCase()));
    const pages=Math.max(1,Math.ceil(list.length/10));
    screenPage=Math.max(0,Math.min(pages-1,screenPage));
    const current=list.slice(screenPage*10,screenPage*10+10);
    const cell=(c,kind)=>'<div data-minute="'+esc(c)+'" data-kind="'+kind+'">'+(kind==="line"?"读取中…":"—")+'</div>';
    $("#results").innerHTML = '<div id="screen-pager" class="line"><button type="button" '+(screenPage===0?"disabled":"")+'>上一页</button><span>'+(screenPage+1)+' / '+pages+'　共 '+list.length+' 家</span><button type="button" '+(screenPage+1>=pages?"disabled":"")+'>下一页</button><small>分时为最近交易日，财务指标按所选报告期列示。</small></div>'+table(
        "公司|涨跌幅|分时走势|对比|行业|总营收同比|归母同比|加权 ROE|每股经营现金流 / 元|公告日期",
        current.map((r) => [
          link(r[0], r[1]),
          cell(r[0],"gain"),cell(r[0],"line"),
          btn(compare.includes(r[0]) ? "移除" : "＋", "pick", r[0]),
          esc(r[2]),
          ...r.slice(4, 7).map(pct),
          num(r[7]),
          esc(r[3]),
        ]),
      );
    const pager=$("#screen-pager");
    pager.firstChild.onclick=()=>{screenPage--;screen(true)};
    pager.querySelectorAll("button")[1].onclick=()=>{screenPage++;screen(true)};
    if(current.length)screenTimer=setTimeout(()=>{
      if(pager.isConnected&&page==="screen")bridge("minuteRows",{codes:current.map(r=>r[0]).join(",")});
    },220);
    root
      .querySelectorAll('[data-do="rule"]')
      .forEach((b) => b.classList.toggle("active", b.dataset.key === category));
  }
  const shTime=b=>new Date(b.timestamp+8*3600000).toISOString().slice(0,16).replace("T"," ");
  const candleStamp=b=>shTime(b).slice(0,["101","102","103"].includes(period)?10:16);
  function quoteStrip(items, date, locked){
    const el=$("#price-values");
    if(!el)return;
    el.innerHTML='<div><small>'+(locked?"已固定 · 再点取消":"当前读数")+'</small><b>'+esc(date)+'</b></div>'+items.map(([name,text,delta])=>
      '<div><small>'+esc(name)+'</small><strong class="'+color(delta)+'">'+esc(text)+'</strong></div>').join("");
  }
  function readCandle(b,locked=false,index=bars.indexOf(b)){
    const ref=bars[index-1]?.close;
    quoteStrip([["开盘",num(b.open),b.open-ref],["最高",num(b.high),b.high-ref],["最低",num(b.low),b.low-ref],
      ["收盘",num(b.close),b.close-ref],["较上根",ref?pct((b.close/ref-1)*100):"—",b.close-ref],
      ["成交量（手）",num(b.volume,0)]],candleStamp(b),locked);
  }
  function timeChart(){
    const box=$("#candles");
    box.classList.add("ko-session");
    const day=shTime(bars.at(-1)).slice(0,10);
    const elapsed=b=>{
      const t=shTime(b).slice(11), min=Number(t.slice(0,2))*60+Number(t.slice(3));
      if(min<570||min>900||(min>690&&min<780))return -1;
      return min-570-(min>=780?90:0);
    };
    const data=bars.filter(b=>shTime(b).startsWith(day)&&elapsed(b)>=0&&b.close>0);
    if(!data.length){box.textContent="暂无当日连续交易时段的分时数据";return}
    const prev=lastQuote.minutePrev||(lastQuote.stamp?.startsWith(day)?lastQuote.previous:null);
    const mid=prev||data[0].close;
    const prices=data.map(r=>r.close),minPrice=Math.min(...prices),maxPrice=Math.max(...prices);
    const span=Math.max(mid*.001,...prices.map(v=>Math.abs(v-mid)))*1.09;
    const maxVol=Math.max(1,...data.map(b=>b.volume));
    const X=b=>76+888*elapsed(b)/240,Y=v=>174-152*(v-mid)/span;
    const ticks=[2,1,0,-1,-2].map(k=>{
      const price=mid+k*span/2,y=Y(price),ink=k>0?"#c82937":k<0?"#078163":"#56677f";
      return '<path d="M76 '+y+'H964" stroke="'+(k?"#dde4ed":"#8493a8")+'" stroke-dasharray="'+(k?"3 3":"7 4")+'"/><g fill="'+ink+'"><text x="68" y="'+(y+5)+'" text-anchor="end">'+num(price)+'</text><text x="975" y="'+(y+5)+'">'+(prev?pct((price/prev-1)*100):"")+'</text></g>';
    }).join("");
    const hours=["09:30","10:30","11:30 / 13:00","14:00","15:00"].map((text,i)=>{
      const x=76+222*i;
      return '<path d="M'+x+' 22V459" stroke="#e2e8f0"/><text x="'+x+'" y="485" text-anchor="middle">'+text+'</text>';
    }).join("");
    let turnover=0,volume=0,canAverage=stock,avg=[],avgPath="",line="",vol="";
    data.forEach((b,i)=>{
      const prevBar=data[i-1],x=X(b),command=i&&elapsed(b)-elapsed(prevBar)<=1?"L":"M";
      line+=command+x+" "+Y(b.close);
      volume+=b.volume;
      turnover+=b.turnover||0;
      if(b.volume>0&&!(b.turnover>0))canAverage=false;
      const mean=volume?turnover/(volume*100):null;
      if(mean&&(mean<minPrice*.995||mean>maxPrice*1.005))canAverage=false;
      avg.push(mean);
      if(mean)avgPath+=(avgPath?command:"M")+x+" "+Y(mean);
      const color=b.close>=(prevBar?.close??mid)?"#d83b47":"#10916b";
      vol+='<path stroke="'+color+'" stroke-width="2.7" d="M'+x+' 459V'+(459-b.volume/maxVol*91)+'"/>';
    });
    canAverage=canAverage&&!!avgPath;
    box.innerHTML='<div class="line"><b style="color:#245bd2">━ 分时价</b>'+(canAverage?'<b style="color:#b56b04">━ 成交均价</b>':'')+
      '<span>'+(prev?"昨收 "+num(prev):"缺少同日昨收，不计算涨幅")+'</span><span>成交量（手）</span></div><div id="ko-minute-view"><svg viewBox="0 0 1050 498" role="img" aria-label="当日分时价和成交量">'+
      hours+ticks+'<path d="'+line+'" stroke="#245bd2" stroke-width="2.4" stroke-linejoin="round" fill="none"/>'+
      (canAverage?'<path d="'+avgPath+'" fill="none" stroke="#e89716" stroke-width="2"/>':'')+
      '<text x="76" y="356">成交量　峰值 '+num(maxVol,0)+' 手</text>'+vol+'</svg></div>';
    const svg=box.querySelector("svg");
    function read(i,pin=false,show=true){
      const b=data[i],delta=prev?b.close-prev:0;
      const rate=prev?pct(delta/prev*100):"—";
      quoteStrip([["分时价",num(b.close),delta],["涨跌幅",rate,delta],["成交均价",canAverage?num(avg[i]):"—"],
        ["分钟成交量（手）",num(b.volume,0)],["分钟成交额",cashLabel(b.turnover)]],shTime(b),pin);
      if(show)pointHint(svg,X(b),Y(b.close),[shTime(b).slice(11)+(pin?" · 已固定":""),"价格 "+num(b.close)+"　"+rate,"成交 "+num(b.volume,0)+" 手"],pin);
    }
    const latest=()=>read(data.length-1,false,false);
    inspectGraph(svg,data.length,x=>data.reduce((best,b,i)=>Math.abs(X(b)-x)<Math.abs(X(data[best])-x)?i:best,0),read,latest);
    latest();
  }
  function draw() {
    dispose();
    if(period==="today")return timeChart();
    if (!window.klinecharts) {
      note.textContent = "图表组件未载入";
      return;
    }
    chart = klinecharts.init($("#candles"), {
      locale: "zh-CN",
      timezone: "Asia/Shanghai",
      styles: {
        xAxis:{tickText:{size:14}},
        yAxis:{tickText:{size:14}},
        indicator:{tooltip:{text:{size:14}}},
        candle: {
          tooltip:{showRule:"none"},
          type: ["today", "five"].includes(period) ? "area" : "candle_solid",
          bar: {
            upColor: "#cd4943",
            downColor: "#138173",
            upBorderColor: "#cd4943",
            downBorderColor: "#138173",
            upWickColor: "#cd4943",
            downWickColor: "#138173",
          },
        },
      },
    });
    const spec = (name) =>
      params[name] ? { name, calcParams: params[name] } : name;
    if (ma !== "无")
      chart.createIndicator(spec(ma), true, { id: "candle_pane" });
    chart.createIndicator("VOL", false, { height: 80 });
    if (indicator !== "无")
      chart.createIndicator(spec(indicator), false, { height: 105 });
    chart.applyNewData(bars);
    chart.setBarSpace(11);
    const canvas=$("#candles");
    let locked=null,origin=null,cross=null;
    chart.subscribeAction("onCrosshairChange", point=>{cross=point});
    readCandle(bars.at(-1));
    function inspect(e,pin){
      if(!chart||!canvas.isConnected||(!pin&&(locked!=null||e.buttons)))return;
      const x=e.clientX-canvas.getBoundingClientRect().left;
      const i=cross?.kLineData && Math.abs(cross.x-x)<10 ? cross.dataIndex :
        chart.convertFromPixel({x},{paneId:"candle_pane"}).dataIndex;
      const data=bars[i];
      if(!data)return;
      if(pin&&locked===i){unlock();return}
      if(pin)locked=i;
      readCandle(data,pin,i);
      hint(canvas,x,[candleStamp(data)+(pin?" · 已固定":""),"开 "+num(data.open)+"　收 "+num(data.close),"高 "+num(data.high)+"　低 "+num(data.low),"成交量 "+num(data.volume,0)+" 手"],pin);
    }
    function unlock(){locked=null;canvas.querySelector(".ko-chart-hint")?.remove();readCandle(bars.at(-1))}
    canvas.onpointerdown=e=>{origin=[e.clientX,e.clientY]};
    canvas.onpointerup=e=>{
      if(origin&&Math.hypot(e.clientX-origin[0],e.clientY-origin[1])<5)inspect(e,true);
      else unlock();
      origin=null;
    };
    canvas.onpointermove=e=>inspect(e,false);
    canvas.onpointerleave=()=>{if(locked==null)unlock()};
    canvas.onwheel=unlock;
  }
  const days = [
    ["today", "分时"],
    ["five", "五日"],
    ["101", "日 K"],
    ["102", "周 K"],
    ["103", "月 K"],
    ["1", "1 分"],
    ["5", "5 分"],
    ["15", "15 分"],
    ["30", "30 分"],
    ["60", "60 分"],
  ];
  function chartView() {
    const defaults = {
      MACD: [12, 26, 9],
      RSI: [6, 12, 24],
      KDJ: [9, 3, 3],
      BOLL: [20, 2],
      MA: [5, 10, 30, 60],
      EMA: [6, 12, 20],
      BIAS: [6, 12, 24],
      CCI: [14],
      OBV: [30],
    };
    const input = (name) =>
      defaults[name]
        ? "<label>" +
          name +
          ' <input id="par-' +
          name +
          '" value="' +
          (params[name] || defaults[name]).join(",") +
          '"></label>'
        : "";
    $("#chart-panel").innerHTML =
      `<div class="line"><div id="chart-periods">${days.slice(0,5).map(([v,t])=>btn(t,"period",v,v===period?"active":"")).join("")}</div>${sel("cycle", [[period,days.slice(0,5).some(([v])=>v===period)?"更多周期":days.find(([v])=>v===period)[1]],...days.filter(([v])=>v!==period)],period)}${
        stock && !["today", "five"].includes(period)
          ? sel(
              "adjust",
              [
                ["0", "不复权"],
                ["1", "前复权"],
                ["2", "后复权"],
              ],
              adjust,
            )
          : ""
      } 主图 ${sel("main-index", ["MA", "EMA", "BOLL", "SAR", "无"], ma)} 副图 ${sel("sub-index", ["MACD", "KDJ", "RSI", "CCI", "OBV", "BIAS", "无"], indicator)}${btn("全屏", "expand")}</div>
   <details><summary>调整指标参数</summary>${input(ma)}${input(indicator)}${btn("保存参数", "saveparams")}</details>
   <div id="selected-bar" class="line"><div id="price-values"></div>${btn("问这根线","bar-ask")}</div>
   <div id="candles"></div><small><span id="bar-source">${esc(lastQuote.barSource||"东方财富 / 腾讯")}</span> · 拖动平移，滚轮缩放。红涨绿跌 · 最后一根 <span id="bar-time">${new Date(bars.at(-1).timestamp).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai" })}</span> · 价格单位为元或点</small>`;
    if(period==="today"){
      const toolbar=$("#chart-panel .line");
      for(const child of [...toolbar.childNodes]){
        if(child.nodeType===3||["main-index","sub-index"].includes(child.id))child.remove();
      }
      $("#chart-panel details").hidden=true;
      $("#chart-panel > small").innerHTML='<span id="bar-source">'+esc(lastQuote.barSource||"东方财富 / 腾讯")+'</span> · 移动读数，点击固定。横轴按实际交易时段排列。<span id="bar-time"></span>';
    }
    draw();
  }
  function details(q) {
    return (
      (q.source || "腾讯") + "报价 · " + q.stamp +
      "　开 " +
      num(q.open) +
      "　高 " +
      num(q.high) +
      "　低 " +
      num(q.low) +
      "　昨收 " +
      num(q.previous) +
      "　成交额 " +
      (q.amount == null ? "—" : num(q.amount / 10000) + " 亿")
    );
  }
  function detail(data) {
    const q = data.quote;
    lastQuote = q;
    stock = data.stock;
    lastQuote.barSource=data.barSource;
    bars = data.bars;
    main.innerHTML = `<div class="line"><h3>${esc(q.name)}　${esc(q.code)}</h3><b id="price" class="${color(q.change)}">${num(q.price)}　${pct(q.change)}</b>${btn(watch.includes(code) ? "取消关注" : "＋ 关注", "star")}${btn("问 AI", "ask")}${stock?btn("问最新财报","askReport"):""}</div>
   ${stock?'<div id="stock-risk">财报与公告核查中…</div>'+btn("生成研究简报","reportV5",code)+btn("⚠ 风险详情","review",code):""}<p id="quote-info">${esc(q.source||"腾讯")}报价 · ${esc(q.stamp)}　开 ${num(q.open)}　高 ${num(q.high)}　低 ${num(q.low)}　昨收 ${num(q.previous)}　成交额 ${q.amount == null ? "—" : num(q.amount / 10000) + " 亿"}</p>
   <div class="line">${btn("行情", "sub", "chart")}${stock ? btn("一分钟读业绩", "sub", "financial") + (thsEnabled?btn("财务三表","sub","statements"):"") + btn("最新公告", "sub", "events") + btn("十大流通股东", "sub", "holders") + btn("资金流向", "sub", "flow") + btn("财报问答与对比 ↗", "research") : ""}</div><div id="chart-panel"></div><div id="panel" hidden></div>${stock?'<section id="stock-summary">正在读取最新业绩…</section>':""}`;
    chartView();
    if(stock) bridge("stockBrief",{code});
  }
  function timeWindow(el,days,values,update){
    const end=days.length-1;
    const minWidth=el.id==="window-control"?0:1;
    if(end<1){el.textContent="可用历史不足";return}
    const nums=values.filter(v=>Number.isFinite(v)),lo=Math.min(...nums),hi=Math.max(...nums);
    const path=values.map((v,i)=>v==null?"":(i&&values[i-1]!=null?"L":"M")+((i/end)*1000).toFixed(2)+" "+(43-(v-lo)*38/(hi-lo||1)).toFixed(1)).join(" ");
    el.innerHTML=`<div class="ko-window"><svg viewBox="0 0 1000 48" preserveAspectRatio="none"><path d="${path}" stroke="#5877a2" fill="none" stroke-width="1.6"/></svg><div></div>
    <input type="range" min="0" max="${end}" value="0" aria-label="起始交易日"><input type="range" min="0" max="${end}" value="${end}" aria-label="结束交易日"></div>
    <div class="line"><input type="date" aria-label="起始日期"> 至 <input type="date" aria-label="截止日期"><button type="button">完整区间</button><small>拖动两端，或直接输入日期</small></div>`;
    const [a,b,start,finish]=el.querySelectorAll("input"),shade=el.querySelector(".ko-window div");
    function set(i,j,notify=true){
      i=Math.min(end-minWidth,Math.max(0,i));j=Math.max(i+minWidth,Math.min(end,j));
      a.value=i;b.value=j;start.value=days[i];finish.value=days[j];
      start.min=days[0];start.max=days[j-minWidth];finish.min=days[i+minWidth];finish.max=days[end];
      shade.style.left=(i*100/end)+"%";shade.style.right=(100-j*100/end)+"%";
      a.style.zIndex=i>end/2?3:1;
      if(notify)update(i,j)
    }
    a.oninput=()=>set(Math.min(+a.value,+b.value-minWidth),+b.value);
    b.oninput=()=>set(+a.value,+b.value);
    start.onchange=()=>set(Math.min(+b.value-minWidth,days.findIndex(d=>d>=start.value)),+b.value);
    finish.onchange=()=>set(+a.value,days.findLastIndex(d=>d<=finish.value));
    el.querySelector("button").onclick=()=>set(0,end);
    set(0,end,false);return set
  }
  function showRadar(d){
    const names=Object.keys(d.totals),fmt=v=>v==null?"—":num(v/1e8)+" 亿份";
    main.innerHTML=financeTabs()+`<section id="radar"><small>国家队 ETF 持仓观察　·　${names.length} 个行业 / ${d.items.length} 只基金</small>
    <div class="line"><h3>看哪个行业？</h3>${sel("radar-industry",names,"宽基")}<small>市场份额 ${esc(d.days.at(-1)||"暂无")}　持仓报告期 ${esc(d.report)}</small></div>
    <div class="line" id="radar-metrics">${["行业总份额","机构持有份额","机构持仓占比"].map((s,i)=>'<button type="button" data-metric="'+i+'">'+s+'</button>').join("")}
    ${sel("radar-unit",[["D","每日"],["W","每周末值"],["M","每月末值"]],"D")}</div>
    <h3 id="radar-stat"></h3><p id="radar-note"></p><div id="radar-line"></div><div id="radar-span"></div><div id="radar-audit"></div><div id="all-audit"></div>
    <h3>有哪些基金，谁持有？</h3><div class="line" id="radar-pick"></div><div id="radar-detail"></div>
    <small>来源 <a href="https://h-jett.github.io/etf-radar/" target="_blank" rel="noopener">H-Jett / ETF Radar</a> · 公开聚合，仅限已披露样本。份额变化无法识别单一机构的当日成交，报告期间变化也不等于净买入金额。</small></section>`;
    let metric=0;
    const industry=$("#radar-industry"),unit=$("#radar-unit");
    function detail(){
      const f=d.items.find(v=>v.code===$("#radar-fund").value);
      if(!f)return;
      $("#radar-detail").innerHTML='<p>'+esc(f.name+' · '+f.code+'　报告期 '+f.report)+'　合计 '+fmt(f.amount)+'　占基金 '+num(f.ratio)+'%　'+(!(f.previous>0)||!f.previousDate||f.amount==null?'缺上期可比记录':'较 '+esc(f.previousDate)+' 变化 '+fmt(f.amount-f.previous))+'</p>'+table("披露机构|持有份额|占基金比例",f.holders.map(([n,a,r])=>[esc(n),fmt(a),num(r)+"%"]))+'<div id="radar-chart"></div>';
      showKPicker($("#radar-chart"),[[f.code,f.name]],true)
    }
    function members(){
      const items=d.items.filter(v=>v.industry===industry.value).sort((a,b)=>b.amount-a.amount);
      $("#radar-pick").innerHTML=sel("radar-fund",items.map(f=>[f.code,f.name+" · "+fmt(f.amount)]),items[0].code)+"<small>"+items.length+" 只，按披露持有份额排列</small>";
      $("#radar-fund").onchange=detail;detail()
    }
    function renderTrend(){
      const name=industry.value;
      unit.hidden=!!metric;
      for(const b of root.querySelectorAll("[data-metric]"))b.classList.toggle("active",+b.dataset.metric===metric);
      const days=metric?d.dates:d.days;
      const raw=metric?d.groups[name]?.[metric-1]||[]:d.totals[name];
      const grouped=new Map();
      days.forEach((day,i)=>{
        if(metric&&(day>d.report||!["06-30","12-31"].includes(day.slice(5))))return;
        const key=metric||unit.value==="D"?day:unit.value==="M"?day.slice(0,7):Math.floor((Date.parse(day)/86400000+3)/7);
        grouped.set(key,[day,raw[i]==null?null:raw[i]/(metric===2?1:1e8)])
      });
      const points=[...grouped.values()],dates=points.map(p=>p[0]),vs=points.map(p=>p[1]);
      function auditTable(name, el) {
      const checks=d.audit?.[name]||[], latest=checks.at(-1);
      const share=v=>v==null?"—":num(v/1e8);
      const diff=checks.filter(p=>p.state!=="一致");
      el.innerHTML=metric||!latest?"":`<details><summary>${esc(name)} · 交易所复核 · ${checks.length} 天　${diff.length} 天有差异或缺数　｜　点击查看原始值与复核值</summary>
        <p>按当前基金清单汇总，单位为亿份。原有值之和只加总上游有数的行业。复核期内任一成分缺失则留空。更早的曲线来自 ETF Radar，未逐日核验。样本清单可能随披露更新。</p>
        ${table("交易日|原有值之和|沪市|深市|复核合计|原汇总状态",checks.slice().reverse().map(t=>[esc(t.day),share(t.raw),share(t.sh),share(t.sz),share(t.total),esc(t.state+(t.omitted?" · "+t.omitted+" 行业无值":"")+(t.missing.length?" · "+t.missing.join("、"):""))]))}</details>`;
      }
      auditTable(name,$("#radar-audit"));
      auditTable("全部行业",$("#all-audit"));
      $("#radar-note").textContent=metric?"来自半年报、年报前十大持有人。未上榜不代表清仓，无法据此判断今日买卖。":"全体持有人总份额。近期按交易所逐只复算，周、月取期末值。点击下方复核记录查差异。";
      function plot(i,j){
        const arr=vs.slice(i,j+1),valid=arr.filter(v=>v!=null),suffix=metric===2?"%":" 亿份";
        const lo=Math.min(...valid),hi=Math.max(...valid);
        const compare=metric?j-1:i;
        $("#radar-stat").textContent=name+"　"+dates[j]+"　"+(vs[j]==null?"暂无数据":num(vs[j])+suffix)+(vs[j]!=null&&vs[compare]!=null?(metric?"　较上期 ":"　较区间起点 ")+(vs[j]>=vs[compare]?"+":"")+num(vs[j]-vs[compare])+(metric===2?" 个百分点":suffix):"");
        if(!valid.length){$("#radar-line").textContent="该区间没有可核验的记录";return}
        const X=k=>95+750*k/Math.max(1,j-i),height=window.innerWidth<=620?410:225,Y=v=>height-38-(height-63)*(v-lo)/(hi-lo||1);
        const path=arr.map((v,k)=>v==null?"":(k&&arr[k-1]!=null?"L":"M")+X(k).toFixed(1)+" "+Y(v).toFixed(1)).join(" ");
        $("#radar-line").innerHTML='<svg viewBox="0 0 900 '+height+'">'+[0,.5,1].map(k=>'<path stroke="#98a9bd44" d="M95 '+Y(lo+(hi-lo)*k)+'H845"/><text x="87" text-anchor="end" y="'+(Y(lo+(hi-lo)*k)+4)+'">'+num(lo+(hi-lo)*k)+'</text>').join("")+'<path d="'+path+'" stroke="#c62634" stroke-width="2.1" fill="none"/>'+
          arr.map((v,k)=>v!=null&&(metric||arr.length<100||arr[k-1]==null)?'<circle cx="'+X(k)+'" cy="'+Y(v)+'" r="3" fill="#c62634"><title>'+dates[i+k]+" "+num(v)+suffix+'</title></circle>':"").join("")+
          '<text x="95" y="'+(height-7)+'">'+dates[i]+'</text><text x="845" text-anchor="end" y="'+(height-7)+'">'+dates[j]+'</text></svg>';
        const svg=$("#radar-line svg");
        inspectGraph(svg,arr.length,x=>Math.round((x-95)*(arr.length-1)/750),(k,pin)=>{
          const value=arr[k],prev=vs[i+k-1];
          const lines=[dates[i+k]+" · "+name,["基金总份额","机构披露份额","机构披露占比"][metric]+" "+(value==null?"暂无":num(value)+suffix)];
          if(value!=null&&prev!=null) lines.push("较前一期 "+(value>prev?"+":"")+num(value-prev)+(metric===2?" 个百分点":suffix));
          pointHint(svg,X(k),value==null?height-38:Y(value),lines,pin);
        });
      }
      timeWindow($("#radar-span"),dates,vs,plot);plot(0,dates.length-1)
    }
    industry.onchange=()=>{renderTrend();members()};unit.onchange=renderTrend;
    root.querySelectorAll("[data-metric]").forEach(b=>b.onclick=()=>{metric=+b.dataset.metric;renderTrend()});
    renderTrend();members()
  }
  function showKPicker(el,items,manual=false){
    el.innerHTML='<div class="line"><h4>腾讯 · 不复权日 K</h4>'+(manual?'<button type="button" id="load-etf">查看这只基金的日 K</button>':sel("k-fund",items,items[0][0]))+sel("k-length",[[30,"30 日"],[60,"60 日"],[120,"120 日"]],60)+'</div><div id="etf-candles"></div>';
    const run=()=>{ $("#k-length").onchange=null; $("#etf-candles").textContent="正在获取真实日线…";bridge("etfk",{code:manual?items[0][0]:$("#k-fund").value}) };
    if(manual)$("#load-etf").onclick=run;else{$("#k-fund").onchange=run;run()}
  }
  // Tooltip coordinates are local to the chart so scrolling keeps the selection attached.
  function hint(box, x, lines, pinned=false) {
    if (!box) return;
    box.style.position="relative";
    let tip=box.querySelector(":scope > .ko-chart-hint");
    if(!tip){
      tip=document.createElement("div");
      tip.className="ko-chart-hint";
      tip.setAttribute("role","status");
      box.appendChild(tip);
    }
    tip.classList.toggle("locked",pinned);
    tip.replaceChildren(...lines.map((line,i)=>{
      const t=document.createElement(i?"div":"strong");
      t.textContent=line;
      return t;
    }));
    tip.style.left=Math.min(Math.max(0,x<box.clientWidth/2?x+12:x-tip.offsetWidth-12),Math.max(0,box.clientWidth-tip.offsetWidth))+"px";
    return tip;
  }
  function pointHint(svg,x,y,lines,pinned){
    const box=svg.parentElement;
    const pos=new DOMPoint(x,y).matrixTransform(svg.getScreenCTM());
    const rect=box.getBoundingClientRect();
    hint(box,pos.x-rect.left,lines,pinned);
    let guide=box.querySelector(".ko-chart-guide");
    if(!guide){
      guide=document.createElement("div");
      guide.className="ko-chart-guide";
      guide.appendChild(document.createElement("i"));
      box.appendChild(guide);
    }
    const area=svg.getBoundingClientRect();
    guide.style.cssText="top:"+(area.top-rect.top)+"px;height:"+area.height+"px;left:"+(pos.x-rect.left)+"px";
    guide.firstChild.style.top=(pos.y-area.top)+"px";
  }
  function inspectGraph(svg,count,indexAt,read,reset=()=>{}){
    const box=svg.parentElement;
    let pinned=false, index=count-1;
    const clear=()=>{box.querySelectorAll(".ko-chart-hint,.ko-chart-guide").forEach(t=>t.remove());reset()};
    svg.querySelectorAll("title").forEach(t=>t.remove());
    svg.setAttribute("tabindex","0");
    svg.style.cursor="crosshair";
    const at=e=>Math.max(0,Math.min(count-1,indexAt(new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse()).x)));
    svg.onpointermove=e=>{if(!pinned)read(index=at(e),false)};
    svg.onpointerleave=()=>{if(!pinned)clear()};
    svg.onclick=e=>{
      const next=at(e);
      if(pinned&&index===next){pinned=false;clear();return}
      pinned=true;read(index=next,true);
    };
    svg.onkeydown=e=>{
      if(e.key==="Escape"){pinned=false;clear();return}
      if(!["ArrowLeft","ArrowRight","Enter"].includes(e.key))return;
      e.preventDefault();
      index=Math.max(0,Math.min(count-1,index+(e.key==="ArrowLeft"?-1:e.key==="ArrowRight"?1:0)));
      pinned=true;read(index,true)
    };
  }
  function drawETF(d){
    const el=$("#etf-candles");if(!el)return;
    if(d.code!==($("#k-fund")||$("#radar-fund"))?.value)return;
    const period=$("#k-length");
    period.onchange=()=>drawETF(d);
    const b=d.bars.slice(-Number(period.value));
    if(!b.length){el.textContent="暂无可核验的价格";return}
    const hi=Math.max(...b.map(x=>x[3])),lo=Math.min(...b.map(x=>x[4])),x=i=>84+(i+.5)*770/b.length,y=v=>201-174*(v-lo)/(hi-lo||1);
    const label=([day,o,c,h,l])=>d.code+"　"+day+"　开 "+num(o,3)+"　收 "+num(c,3)+"　高 "+num(h,3)+"　低 "+num(l,3);
    el.innerHTML=(d.quote?'<p>同花顺快照 · '+esc(d.quote.stamp)+'　'+num(d.quote.price,3)+' 元　'+pct(d.quote.change)+'</p>':"")+'<strong></strong><svg viewBox="0 0 900 240">'+[0,.5,1].map(k=>'<path stroke="#98a9bd44" d="M84 '+y(lo+(hi-lo)*k)+'H854"/><text text-anchor="end" x="78" y="'+(y(lo+(hi-lo)*k)+4)+'">'+num(lo+(hi-lo)*k,3)+'</text>').join("")+b.map(([day,o,c,h,l],i)=>{
      const col=c>=o?"#cd2635":"#087a58",w=520/b.length;
      return `<g><title>${label(b[i])}</title><path stroke="${col}" d="M${x(i)} ${y(h)}V${y(l)}"/><rect x="${x(i)-w/2}" y="${y(Math.max(o,c))}" width="${w}" height="${Math.max(1,Math.abs(y(o)-y(c)))}" fill="${c>=o?"white":col}" stroke="${col}"/></g>`
    }).join("")+'<text x="84" y="232">'+b[0][0]+'</text><text x="854" y="232" text-anchor="end">'+b.at(-1)[0]+'</text></svg><small>腾讯行情 · 截至 '+b.at(-1)[0]+'。价格与净申赎的发布日期可能不同。</small>';
    el.querySelector("strong").textContent=label(b.at(-1));
    const svg=el.querySelector("svg");
    inspectGraph(svg,b.length,px=>Math.floor((px-84)*b.length/770),(i,lock)=>{
      const [date,o,c,h,l]=b[i];
      el.querySelector("strong").textContent=label(b[i]);
      pointHint(svg,x(i),y(c),[date+" · 元","开 "+num(o,3)+"　收 "+num(c,3),"高 "+num(h,3)+"　低 "+num(l,3)],lock);
    },()=>{el.querySelector("strong").textContent=label(b.at(-1))});
  }
  function showPulse(source,wide=!!source.wide,initial=null) {
    const single=wide==="single";
    const segment=source.segments?.[wide]?wide:null;
    if(single)wide=false;
    const d=single?{ratios:{},points:source.single.values.map(([day,nav,units,change,total,indirect])=>({
      day,nav,units,sh:units,scale:nav!=null&&units!=null?nav*units/1e8:null,total,
      count:total==null?0:1,items:[["510050.SH","上证50ETF",change,nav,total]],
      missing:[],indirect:indirect?["510050.SH"]:[]
    })).reverse()}:segment?source.segments[segment]:wide?source.wide:source;
    const baskets=[];
    if(source.wide)baskets.push([1,"沪深宽基 · "+source.wide.points[0].items.length+" 只"]);
    baskets.push([0,"沪市精选 · 5 只"]);
    for(const [label,item] of Object.entries(source.segments||{})){
      if(item.points.length)baskets.push([label,label+" ETF · "+item.points[0].items.length+" 只样本"]);
    }
    if(source.single?.values.length)baskets.push(["single","上证50ETF · 510050"]);
    const releases=d.disclosures||[];
    const all = d.points, r = all[0], s = r.scenario, n = Object.keys(d.ratios).length;
    const signed = x => x == null ? "—" : (x>0?"+":"")+num(x);
    const mark = x => '<b class="'+color(x)+'">'+signed(x)+'</b>';
    const direction = x => x == null ? "数据未齐" : x>0 ? "净申购 ↑" : x<0 ? "净赎回 ↓" : "持平";
    const flowText = x => '<b class="'+color(x)+'">'+direction(x)+(x==null?"":" "+(x>0?"+":"")+cashLabel(x*1e8))+'</b>';
    let streak = 0;
    for (const p of all) {
      if (p.total == null || Math.sign(p.total)!==Math.sign(r.total)) break;
      streak++;
    }
    const more=(source.groups||[]).filter(v=>!["创业板","科创板","沪深300","中证500","中证1000","上证50"].includes(v));
    const group=segment||(single?"上证50ETF":wide?"沪深宽基":"沪市精选");
    const active=segment&&source.selected===segment;
    const sample=active?source.scope:"core";
    const rolling=k=>all.length>=k&&all.slice(0,k).every(p=>p.total!=null&&!p.quality)?all.slice(0,k).reduce((a,p)=>a+p.total,0):null;
    const historyComparable=[];
    for(const p of all.slice(1)){
      if(p.total==null||p.quality||p.items.length!==r.items.length)break;
      historyComparable.push(p.total)
    }
    const avg=historyComparable.length>=20&&r.total!=null?historyComparable.reduce((a,v)=>a+v,0)/historyComparable.length:null;
    main.innerHTML = financeTabs() + `<div id="pulse-dashboard">
      <section><strong>宽基 ETF 净申赎与机构持仓估算</strong>　<small>点击下方分类切换观察对象，左右滑动查看更多</small>
      <div id="pf-switch">${["沪深宽基","创业板","科创板","沪深300","中证500","中证1000","上证50"].map(v=>'<button type="button" title="查看'+v+'的 ETF 份额与净申赎" class="'+(v===group?"active":"")+'">'+v+'</button>').join("")}
      ${sel("v5-more",[["","更多指数"],...more],more.includes(group)?group:"")}</div>
      <div class="line"><b>正在看 · ${esc(group)}</b>${segment?sel("pf-scope",[["core","核心 ETF"],["disclosed","机构已披露样本"],["market","同指数 · 目录样本"]],sample)+sel("pf-dynamic",[["0","固定样本"],["1","动态 · 按成立日加入"]],active&&source.dynamic?"1":"0"):""}<small>${source.asof?"目录 "+esc(source.asof.slice(0,10))+" · 现存样本，历史清盘及更名可能未覆盖":"未更新目录，仅基础样本。运行 scripts/refresh_etfs.py 可补充。"}</small></div>
      <p role="status">${esc(source.warning||"")}</p></section>
      <section><div class="pf-head"><h3>${esc(segment||"宽基")} ETF 资金观察</h3><small>${segment?"仅统计所列样本":single?"上证50ETF":wide?"沪深宽基":"沪市精选"} · 截至 ${esc(r.day)} · 单位 亿元</small></div>
      <div class="pf-head">${sel("pf-basket",baskets,single?"single":wide?1:0)}<small>${single?"净值 "+all.at(-1).day+" 起 · 份额 "+(source.single.first||"暂无"):(active&&source.dynamic?"动态样本 ":"固定样本 ")+all.at(-1).day+" 起"}　<button id="pf-earliest" type="button">查看最早记录</button></small></div><div class="pf-cards">
        <div>全体持有人 · 估算净申赎<strong>${flowText(r.total)}</strong>${streak>1&&r.total?"连续 "+streak+" 个交易日"+(r.total>0?"净申购":"净赎回")+" · ":""} ${r.count}/${r.items.length} 只</div>
        ${single?"<div>上证50ETF · 单位净值<strong>"+num(r.nav,4)+"</strong>元 / 份 · 未复权</div>":`<div>国家队持仓情景估值 · ${n} 只<strong>${num(s?.value)}</strong>假设 ${esc(d.report)} 持有占比不变</div>`}
        <div>样本总规模 · ${r.items.length} 只<strong>${num(r.scale)}</strong>基金总份额 × 当日单位净值</div>
      </div>
      ${s?`<p>持仓情景较 ${esc(r.base)} 变化 ${mark(s.delta)} 亿，其中净值影响 ${mark(s.price)} 亿，份额影响 ${mark(s.shares)} 亿。</p>`:""}
      <p>近 5 日 ${mark(rolling(5))} 亿　近 20 日 ${mark(rolling(20))} 亿　${avg==null?"连续可比历史不足，暂不排名":"较此前 "+historyComparable.length+" 日均值 "+mark(r.total-avg)+" 亿　历史百分位 "+num(historyComparable.filter(v=>v<=r.total).length/historyComparable.length*100,1)+"%"}</p>
      <small>净申赎涵盖全部持有人，与二级市场成交额不同，无法确认国家队哪天买卖。机构占比来自历史报告期，非当前披露。 ${d.report&&Date.parse(r.day)-Date.parse(d.report)>184*86400000?"⚠ 持仓快照距统计日已超半年。":""}</small>
      <details><summary>逐只核对 · 产品、规模与历史持有人</summary>${table("名称 / 资料|管理人|跟踪标的|总份额（亿份）|净值（元）|规模（亿元）|估算净申赎|历史持有（亿份）|占比|报告期末 / 核对",r.items.map(([c,name,,price,x])=>{
        const t=source.profiles?.[c],a=source.holders?.[c],b=source.extra?.[c],h=b&&(!a||b.report>=a.report)?b:a;
        const u=r.shares?.[c],conflict=a?.report&&a.report===b?.report&&a.amount!=null&&Math.abs(a.amount-b.amount)>1;
        return ['<a target="_blank" rel="noopener" href="https://fundf10.eastmoney.com/jbgk_'+esc(c.slice(0,6))+'.html">'+esc(name+" "+c)+'</a>',esc(t?.manager||"—"),esc(t?.target||"—"),num(u?u/1e4:null),num(price,4),num(u&&price?u*price/1e4:null),flowText(x),num(h?.amount==null?null:h.amount/1e8),h?.ratio!=null?num(h.ratio)+"%":"—",h?'<a target="_blank" rel="noopener" href="'+(h===b?"https://stock.finance.sina.com.cn/fundInfo/view/FundInfo_JJCYR.php?symbol="+esc(c.slice(0,6)):"https://h-jett.github.io/etf-radar/")+'">'+esc(h.report)+'</a>'+(conflict?" ⚠ 统计范围或来源有差异":""):"未收录"];
      }))}<small>机构按各来源汇总名单展示。报告期末不是公告日，不用于当时交易。净申赎估算按交易所日份额差 × 单位净值。</small></details>
      ${releases.length?`<details id="pf-reports"><summary>宽基机构持仓披露 · ${releases[0][0]} 至 ${releases.at(-1)[0]}</summary><p>半年报、年报中的宽基机构持有份额，来自 ETF Radar。各期样本可能不同，未披露不等于清仓。</p>${table("报告期末|披露份额 / 亿份",releases.slice().reverse().map(([day,x])=>[esc(day),num(x)]))}</details>`:""}
      <details><summary>查看估算方法与数据来源</summary>${single?"<p>上证50ETF 早期按净值披露日绘制。缺少份额、前一日份额或有效净值时不估算资金流向。</p>":`<p>${r.items.map(([c,name])=>esc(name)+" "+(d.ratios[c]==null?"未纳入":num(d.ratios[c])+"%")).join("　")}</p>
      <p>情景估值按每只基金规模乘上述历史占比加总。净值影响按上期份额计算，份额影响按本期净值计算。两者均乘历史占比，不等于真实交易金额。</p>`}
      <p>每日净申赎按相邻交易日总份额差 × 当日单位净值估算，未乘机构占比。分红日、缺数日暂停合计，拆分或数据修订可能造成偏差。仅统计今天以前的交易日。</p>
      <a href="https://www.sse.com.cn/assortment/fund/home/" target="_blank" rel="noopener">上交所</a> · <a href="https://fund.szse.cn/" target="_blank" rel="noopener">深交所</a> · 天天基金单位净值 · <a href="https://h-jett.github.io/etf-radar/" target="_blank" rel="noopener">ETF Radar 持有人整理</a></details></section>
      <section id="pulse-flow">
        <div class="pf-head"><h3>份额与净申赎</h3><div id="pf-range"></div></div>
        <div id="pf-graphs">
          <div class="pf-panel"><select id="pf-mode" aria-label="折线指标">${single?'<option value="nav">单位净值 · 元</option>':""}<option value="units">基金总份额 · 亿份</option><option value="scale">基金总规模 · 亿元</option>${single?"":'<option value="held">国家队情景份额 · 亿份</option>'}</select><div id="pf-line"></div><small id="pf-explain"></small></div>
          <div class="pf-panel"><h4>每日估算净申赎 · 亿元</h4><div id="pf-chart"></div><small><b class="up">＋ 净申购 ↑</b>　<b class="down">－ 净赎回 ↓</b>　灰点：未估算 · 全体持有人</small></div>
        </div>
        <div id="pf-events"></div><div id="pf-span"></div>
        <div id="pf-stat"></div><div id="pf-readout"></div><p id="pf-source"></p>
      <div id="pf-detail"></div></section></div><section id="pulse-k"></section>`;
    function switchGroup(region,scope="core",dynamic="0"){
      if(region==="沪深宽基")region="";
      const v={region,scope,dynamic};
      try{localStorage.setItem("ko-pulse-selection",JSON.stringify(v))}catch{}
      if(!source.selected&&scope==="core"&&dynamic==="0"&&(!region||(source.segments?.[region]&&source.selected!==region))){
        pending={};
        showPulse({...source,selected:region,scope,dynamic:false,warning:""},region||!!source.wide);
        return;
      }
      note.textContent="正在核对 "+(region||"沪深宽基")+" 数据…";bridge("pulse",v)
    }
    $("#pf-switch").querySelectorAll("button").forEach(b=>b.onclick=()=>switchGroup(b.textContent));
    $("#v5-more").onchange=e=>{if(e.target.value)switchGroup(e.target.value,"market")};
    if(segment)$("#pf-scope").onchange=$("#pf-dynamic").onchange=()=>switchGroup(group,$("#pf-scope").value,$("#pf-dynamic").value);
    $("#pf-basket").value=segment||(single?"single":wide?"1":"0");
    $("#pf-basket").onchange=e=>source.groups?.includes(e.target.value)?switchGroup(e.target.value):showPulse(source,["0","1"].includes(e.target.value)?e.target.value==="1":e.target.value,[days[left],days[right],days[focus]]);
    $("#pf-graphs").before(Object.assign(document.createElement("small"),{textContent:"移动查看数值，点击固定，再点同一处取消。拖动平移，滚轮缩放。"}));
    const history=all.slice().reverse(),days=history.map(p=>p.day),end=days.length-1;
    let left=0,right=end,focus=end,pinned=null;
    const years=[...new Set(days.map(day=>day.slice(0,4)))];
    const event=days.indexOf("2024-09-24");
    const graph=$("#pf-graphs");
    function draw(i,j) {
      left=i;right=j;
      if(pinned!=null&&(pinned<i||pinned>j))pinned=null;
      $("#pf-year").value=days[i].slice(0,4)===days[j].slice(0,4)?days[i].slice(0,4):"";
      if(focus<i||focus>j)focus=j;
      const rows=history.slice(i,j+1),valid=rows.filter(p=>p.total!=null);
      if(single&&days[j]<source.single.first)$("#pf-mode").value="nav";
      const key=$("#pf-mode").value, vals=rows.map(p=>key==="units"?(p.units==null?null:p.units/1e8):p[key]);
      const span=rows.length,step=484/span,X=k=>72+(k+.5)*step;
      $("#pf-events").innerHTML=rows.filter(p=>p.event).map(p=>`<small>${p.day} · ${esc(p.event[0])}　${esc(p.event[1])} <a href="${esc(p.event[2])}" target="_blank" rel="noopener">查看公告 ↗</a></small>`).join("");
      const covered=rows.filter(p=>p.units!=null).length;
      $("#pf-stat").innerHTML=`份额完整 ${covered}/${span} 天　净申赎可估算 ${valid.length}/${span} 天　净申购 ${valid.filter(p=>p.total>0).length} 天　净赎回 ${valid.filter(p=>p.total<0).length} 天　完整区间合计 ${mark(valid.length===span?valid.reduce((v,p)=>v+p.total,0):null)} 亿`+
        (covered<span&&!single?"<p>部分日期缺少基金份额，未补零。下方选择交易日可查缺失代码。"+(sample==="market"&&["创业板","科创板","沪深300","中证500","中证1000","上证50"].includes(group)?"也可切换到有历史记录的核心样本。":"")+"</p>":"");
      function chart(values,line) {
        const finite=values.filter(Number.isFinite);
        if(!finite.length)return '<div class="pf-empty">'+(single&&source.single.first&&rows.at(-1).day<source.single.first?"本地份额记录始于 "+source.single.first+"，此前仅可查看单位净值。":line&&key==="held"?"这段时间没有可用的持仓情景数据，请切换到基金总份额。":line?"区间没有完整数据，查看下方明细。":"缺相邻份额、净值或变动待核实，未估算。")+'</div>';
        let lo=Math.min(...finite),hi=Math.max(...finite);
        if(!line){lo=Math.min(0,lo);hi=Math.max(0,hi)}
        if(hi===lo){lo-=1;hi+=1}
        const Y=v=>+(24+(hi-v)*186/(hi-lo)).toFixed(2);
        const ticks=[hi,(hi+lo)/2,lo];
        const precision=line&&key==="nav"?4:1;
        // A suspended flow estimate does not invalidate the observed level.
        // Dynamic baskets only add members, so a count change starts a new segment.
        const startsLine=k=>!k||!Number.isFinite(values[k-1])||rows[k].items.length!==rows[k-1].items.length;
        const path=line?values.map((v,k)=>!Number.isFinite(v)?"":(startsLine(k)?"M":"L")+X(k).toFixed(2)+" "+Y(v)).join(" "):"";
        return `<svg viewBox="0 0 572 248" aria-label="${line?"份额或规模趋势":"净申赎金额"}">
          ${ticks.map(t=>`<path d="M72 ${Y(t)}h484" stroke="currentColor" opacity=".12"/><text x="66" text-anchor="end" y="${Y(t)+4}">${num(t,precision)}</text>`).join("")}
          ${line?'<path d="'+path+'" stroke="#3468ba" stroke-width="2.2" fill="none"/>':'<path d="M72 '+Y(0)+'h484" stroke="currentColor" opacity=".35"/>'}
          ${values.map((v,k)=>{
            const h=v==null?0:Math.abs(Y(v)-Y(0));
            return `<g data-i="${k}"><title>${rows[k].day} · ${v==null?(line?"缺数据":"未估算"):(line?num(v,precision):signed(v))+(line&&key==="nav"?" 元":line&&key!=="scale"?" 亿份":" 亿元")}</title>
            ${line&&rows[k].event?'<path d="M'+X(k)+' 18v197" stroke="#bd7724" stroke-dasharray="4 3"/>':""}
            <rect x="${X(k)-step/2}" width="${step}" height="221" fill="transparent"/>
            ${v==null?`<circle cx="${X(k)}" cy="216" r="2" fill="#8996aa"/>`:line?`<circle cx="${X(k)}" cy="${Y(v)}" r="${span<=30||startsLine(k)?2.6:0}" fill="#3468ba"/>`:`<rect x="${X(k)-step*.38}" y="${Math.min(Y(0),Y(v))}" width="${step*.76}" height="${h}" fill="${v>0?"#d83942":"#138060"}"/>`}</g>`;
          }).join("")}
          <text x="72" y="239">${rows[0].day}</text><text x="556" y="239" text-anchor="end">${rows.at(-1).day}</text></svg>`;
      }
      $("#pf-chart").innerHTML=chart(rows.map(p=>p.total),false);
      $("#pf-line").innerHTML=chart(vals,true);
      const inspect=(k,locked)=>{
        const p=rows[k];
        if(!p)return;
        for(const box of [$("#pf-chart"),$("#pf-line")]){
          const svg=box.querySelector("svg"), g=box.querySelector('g[data-i="'+k+'"]');
          if(!svg||!g)continue;
          const bar=g.querySelector("rect:nth-of-type(2)");
          const y=bar?+bar.getAttribute("y")+(p.total<0?+bar.getAttribute("height"):0):+(g.querySelector("circle")?.getAttribute("cy")||216);
          const money=p.total==null?(p.event?"份额合并":p.quality==="样本变更"?"样本变更":p.quality?"跳变待核实":"数据不齐")+"，未估算":direction(p.total)+" "+(p.total>0?"+":"")+cashLabel(p.total*1e8);
          const metric=$("#pf-mode").selectedOptions[0].text.split(" · ")[0]+" "+(vals[k]==null?"未披露":num(vals[k],key==="nav"?4:2)+(key==="nav"?" 元":key==="scale"?" 亿元":" 亿份"));
          pointHint(svg,X(k),y,[p.day+(locked?" · 已固定":""),money,metric,"全体持有人 · "+p.count+"/"+p.items.length+" 只有效"],locked);
          const line=box.querySelector(".ko-chart-hint div");if(line && p.total) line.style.color=p.total>0?"#ff959e":"#65edbe";
        }
      };
      const clear=()=>graph.querySelectorAll(".ko-chart-hint,.ko-chart-guide").forEach(n=>n.remove());
      graph.querySelectorAll("title").forEach(t=>t.remove());
      graph.onpointerover=e=>{
        const g=e.target.closest("g[data-i]");
        if(!e.buttons&&pinned==null&&g)inspect(+g.dataset.i,false);
      };
      graph.onpointerleave=()=>{if(pinned==null)clear()};
      if(pinned!=null)inspect(pinned-left,true);
      $("#pf-explain").textContent=key==="nav"?"单位净值未复权，早期按披露日绘制。":key==="held"?"仅从 "+d.report+" 起按该期占比估算，非每日披露。":key==="scale"?"净值和份额共同影响规模。":(active&&source.dynamic?"动态样本 · 成员变化时分段":"基金总份额 · 不代表净申赎")+" · 缺份额时留空";
      $("#pf-range").querySelectorAll("[data-range]").forEach(b=>b.classList.toggle("active",+b.dataset.range===span&&j===end));
      function select(i) {
        const p=rows[i];
        focus=left+i;
        $("#pf-line .chosen")?.classList.remove("chosen");
        $("#pf-line g[data-i='"+i+"']")?.classList.add("chosen");
        const units=v=>v==null?"—":num(v/1e8);
        $("#pf-readout").textContent=p.day+(single?"　净值 "+num(p.nav,4)+" 元":"")+"　总份额 "+units(p.units)+" 亿份　沪市 "+units(p.sh)+(wide?"　深市 "+units(p.sz):"")+"　"+(p.held==null?"":"情景份额 "+num(p.held)+" 亿份　")+"规模 "+num(p.scale)+" 亿元"+(p.missing.length?"　缺份额 "+p.missing.join("、"):"");
        $("#pf-chart .chosen")?.classList.remove("chosen");
        $("#pf-chart g[data-i='"+i+"']")?.classList.add("chosen");
        const prior=history[focus-1], change=p.units!=null&&prior?.units?(p.units/prior.units-1)*100:null;
        if(p.quality)$("#pf-readout").textContent+=" ⚠ "+p.quality;else if(change!=null)$("#pf-readout").textContent+="　份额日变动 "+pct(change);
        if(single&&p.units==null)$("#pf-readout").textContent=p.day+"　单位净值 "+num(p.nav,4)+" 元";
        else if(p.count<p.items.length)$("#pf-readout").textContent+="　未估算净申赎 "+p.items.filter(t=>t[4]==null).map(t=>t[0]).join("、");
        const previous=(d.disclosures||[]).filter(t=>t[0]<=p.day).at(-1);
        const next=(d.disclosures||[]).find(t=>t[0]>p.day);
        $("#pf-source").textContent=single&&(!source.single.first||p.day<source.single.first)?"该时期仅显示天天基金历史净值，暂无可核验的每日份额及净申赎。":(p.indirect?.length?"本日或前一日有 "+p.indirect.length+" 只使用 ETF Radar 历史份额补齐。":p.missing.length?"交易所份额未齐。":"份额取自交易所。")+
          (previous?" 宽基机构披露合计（各期样本可能变化）　"+previous[0]+" 为 "+num(previous[1])+" 亿份"+(next?"；"+next[0]+" 为 "+num(next[1])+" 亿份":"")+"。报告期末数据无法确认当日买卖。":"");
        $("#pf-detail").innerHTML=`<div class="pf-head"><select aria-label="明细交易日">${rows.map((t,j)=>`<option value="${j}" ${i===j?"selected":""}>${esc(t.day)}</option>`).reverse().join("")}</select>${flowText(p.total)}</div>`+
          table("跟踪标的|份额变化 / 万份|单位净值 / 元|净申赎估算",p.items.map(([c,name,v,price,x])=>['<button type="button" data-fund="'+esc(c)+'" class="link">'+esc(name+" · "+c)+'</button>',mark(v),num(price,4),flowText(x)]));
        $("#pf-detail").onclick=e=>{if(e.target.dataset.fund&&$("#k-fund")){const pick=$("#k-fund");pick.value=e.target.dataset.fund;pick.onchange();pick.scrollIntoView({block:"center"})}};
        $("#pf-detail select").onchange=e=>{const k=+e.target.value;pinned=left+k;select(k);inspect(k,true)};
      }
      select(focus-left);
    }
    const slider=$("#pf-span");
    const set=timeWindow(slider,days,history.map(p=>single?p.nav:p.units),draw)||(()=>draw(0,0));
    const range=$("#pf-range");
    range.innerHTML=sel("pf-year",[["","按年查看"],...years.slice().reverse().map(y=>[y,y+" 年"])],"")+[20,60,120,250].filter(k=>k<=days.length).map(k=>`<button type="button" data-range="${k}">${k} 日</button>`).join("")+
      (event<0?"":'<button type="button" data-event="924">回看 9·24</button>')+
      '<button type="button" data-zoom=".65" aria-label="放大时间轴">＋</button><button type="button" data-zoom="1.55" aria-label="缩小时间轴">−</button>';
    $("#pf-year").onchange=e=>{
      const y=e.target.value;
      if(!y)return;
      const i=days.findIndex(day=>day.startsWith(y)),j=days.findLastIndex(day=>day.startsWith(y));
      focus=i;
      if(single&&days[i]<source.single.first)$("#pf-mode").value="nav";
      set(i,j);
    };
    $("#pf-earliest").onclick=()=>{focus=0;$("#pf-mode").value=single?"nav":"units";set(0,Math.min(end,59))};
    function move(start,len){
      len=Math.min(days.length,Math.max(2,len));
      const a=Math.max(0,Math.min(Math.round(start),days.length-len));
      set(a,a+len-1);
    }
    function zoom(factor,anchor){
      const len=right-left+1,next=Math.max(2,Math.min(days.length,Math.round(len*factor)));
      move(left+(len-next)*anchor,next);
    }
    range.onclick=e=>{
      const b=e.target.dataset;
      if(b.range){focus=end;move(end+1-Number(b.range),Number(b.range))}
      if(b.zoom)zoom(+b.zoom,(focus-left)/Math.max(right-left,1));
      if(b.event){focus=event;$("#pf-mode").value="units";move(event-14,36)}
    };
    $("#pf-mode").onchange=()=>draw(left,right);
    graph.onwheel=e=>{
      const box=e.target.closest("#pf-line,#pf-chart");
      if(!box||!e.deltaY)return;
      e.preventDefault();
      const rect=box.getBoundingClientRect();
      zoom(e.deltaY>0?1.25:.8,Math.max(0,Math.min(1,((e.clientX-rect.left)/rect.width*572-72)/484)));
    };
    function drag(el,track){
      let start=null;
      el.onpointerdown=e=>{
        if(e.button!==0)return;
        const box=track?el.parentElement:e.target.closest("#pf-line,#pf-chart");
        if(!box)return;
        start={x:e.clientX,a:left,b:right,w:box.clientWidth,index:e.target.closest("g[data-i]")?.dataset.i};
        el.setPointerCapture(e.pointerId);
      };
      el.onpointermove=e=>{
        if(!start||!el.hasPointerCapture(e.pointerId))return;
        const dist=e.clientX-start.x;
        if(Math.abs(dist)<3&&!start.moved)return;
        start.moved=true;
        const len=start.b-start.a+1;
        move(start.a+dist/start.w*(track?end:-len*572/484),len);
      };
      el.onpointerup=()=>{
        if(start&&!start.moved&&start.index!=null){
          focus=left+Number(start.index);
          pinned=pinned===focus?null:focus;
          draw(left,right);
        }
        start=null;
      };
      el.onpointercancel=()=>{start=null};
    }
    drag(graph,false);
    if(slider.querySelector(".ko-window div")){
      drag(slider.querySelector(".ko-window div"),true);
      slider.querySelector("small").textContent="拖两端缩放，拖中间平移；图上可滚轮缩放";
    }
    if(initial&&initial[1]>=days[0]){
      focus=days.findIndex(day=>day>=initial[2]);
      set(days.findIndex(day=>day>=initial[0]),days.findLastIndex(day=>day<=initial[1]));
    }else set(Math.max(0,end-59),end);
    showKPicker($("#pulse-k"),r.items.map(f=>[f[0],f[1]]));
  }
  function showHistory(d) {
    if (!d.items.length)
      return "<p>还没有这版参数的记录。保存策略后点「记录现在」，或开启自动跟踪并保持应用运行。</p>";
    const first = d.items[0],
      compare = d.items.length > 1;
    return (
      "<h3>我的观察名单 · " +
      esc(first.time.slice(0, 16).replace("T", " ")) +
      "</h3><p>" +
      esc(first.summary) +
      "</p><p>" +
      (compare
        ? "和 " +
          esc(d.items[1].time.slice(0, 10)) +
          " 的名单比较。移出只表示离开前列。"
        : "已建立第一份记录。下次跨日记录后会显示新增、移出与名次变化。") +
      "</p>" +
      table(
        "名次|名称|代码|相比上次",
        d.changes.map(([code, n, i, prev]) => [
          i,
          esc(n),
          esc(code),
          !compare
            ? "首次记录"
            : prev == null
              ? "新增"
              : prev === i
                ? "持平"
                : prev > i
                  ? "上升 " + (prev - i)
                  : "下降 " + (i - prev),
        ]),
      ) +
      "<p>移出名单　" +
      (d.removed.map(([c, n]) => esc(n + " " + c)).join("、") || "无") +
      "</p><details><summary>最近 30 次记录</summary>" +
      table(
        "记录时点|入围总数|观察名单",
        d.items.map((x) => [
          esc(x.time),
          x.total,
          esc(x.picks.map((p) => p[1]).join("、")),
        ]),
      ) +
      "</details>"
    );
  }
  function riskPanel(d) {
    const cases=d.stats[0].scenarios;
    if(!cases)return "";
    const ep=d.stats[0].episode;
    return '<section id="risk-report"><div class="line"><h3>这段回测中，最难熬的是哪一段？</h3><button type="button" id="risk-export">导出净值 JSON</button></div>'+
      '<p>完整回测 · '+(ep?'从 '+esc(ep.peak)+' 到 '+esc(ep.bottom)+'，策略最大回撤 '+pct(d.stats[0].drawdown)+'。'+(ep.recovered?'谷底后 '+ep.sessions+' 个交易日回到原高点（'+esc(ep.recovered)+'）。':'截至期末仍未回到原高点。'):'策略期内没有出现回撤。')+'</p>'+
      '<div class="line"><label>期初分给策略的资金 '+sel("risk-allocation",cases.map(s=>[s.allocation,s.allocation+"%"]),50)+'</label><button type="button" id="risk-locate">查看最大回撤区间</button></div>'+
      '<div id="risk-comparison"></div><small>仅在期初分配一次，其余现金按零收益计算，不再平衡。最长低于前高按连续收盘记录计数。拖动下图只改变视图，重新回测才会更新本表。导出含完整日期和三组净值，不含账户、持仓与密钥。</small></section>';
  }
  function bindRisk(d,dates,original,setSpan) {
    const alloc=$("#risk-allocation");
    if(!alloc)return;
    const cases=d.stats[0].scenarios;
    const renderRisk=()=>{
      const pick=cases.find(s=>s.allocation===Number(alloc.value));
      const entries=[["当前策略",cases[0]],...(pick===cases[0]?[]:[["策略 "+pick.allocation+"% ＋ 现金 "+(100-pick.allocation)+"%",pick]]),[d.results?"等权持有":"买入持有",d.stats[1]],...(d.market?[[d.market.name,d.stats[2]]]:[])];
      $("#risk-comparison").innerHTML=table("方案|累计收益|最大回撤|最差连续 5 日|最长低于前高",entries.map(([label,s])=>[esc(label),pct(s.gain),pct(s.drawdown),pct(s.worst5?.gain),s.longest+" 个交易日"]))+
        (pick.worst5?"<p>所选方案最差的连续 5 日为 "+esc(pick.worst5.start)+" 至 "+esc(pick.worst5.end)+"，收益 "+pct(pick.worst5.gain)+"。</p>":"");
    };
    alloc.onchange=renderRisk;
    renderRisk();
    const ep=cases[0].episode;
    $("#risk-locate").disabled=!ep;
    $("#risk-locate").onclick=()=>{
      setSpan(Math.max(0,dates.indexOf(ep.peak)),Math.max(1,dates.indexOf(ep.recovered||dates.at(-1))));
      $("#window-note").scrollIntoView({block:"center"});
    };
    $("#risk-export").onclick=()=>{
      const data={schema:"knowledgeops.nav.v1",dates,strategy:original[0],hold:original[1],benchmark:original[2]};
      const url=URL.createObjectURL(new Blob([JSON.stringify(data)],{type:"application/json"}));
      const a=document.createElement("a");a.href=url;a.download="knowledgeops-"+dates[0]+"-"+dates.at(-1)+".json";a.click();
      setTimeout(()=>URL.revokeObjectURL(url),30000);
    };
  }
  function windowReview(windows,jump){
    if(!windows)return "";
    return '<details id="entry-review"><summary>历史验证 · 买入后持有 5、10、20 日会怎样？</summary>'+
      '<p>从模拟买入当天的开盘价起算，分别在 5、10、20 个交易日后开盘退出，按实际可用日线计数。每笔按投入资金计算，扣双边费用、滑点及卖出税，忽略原卖出条件。点击最差结果回看买入日。</p>'+
      table("持有期|有效次数|正收益占比|平均收益|中位收益|最差收益|任意入场均值（次数）|剔除：不足 / 重叠 / 无法成交",windows.map(w=>[
        w.days+" 日",w.count,w.win==null?"—":num(w.win)+"%",pct(w.average),pct(w.median),w.worst?jump(w.worst[0],pct(w.worst[1])):"—",
        pct(w.baseline)+"（"+w.baselineCount+"）",[w.short,w.overlap,w.blocked].join(" / ")
      ]))+
      '<small>同一持有期内只保留不重叠的有效样本。对照为同一标的全区间可成交的等长窗口，允许重叠。小样本及不可成交日会影响结果，不能视作未来概率或完整策略收益。</small></details>';
  }
  function replayNotes(d){
    if(!d.diagnostics)return "";
    const m=d.diagnostics,rows=d.ledger,s=d.stats[0],c=d.config;
    const jump=(i,t)=>'<button type="button" data-jump="'+i+'">'+t+'</button>';
    const heat=k=>{
      const a=m.periods[k];
      return !a?"—":'<button type="button" data-month="'+k+'" style="background:rgba('+(a.gain>0?"214,42,55":"0,142,100")+','+Math.min(.45,Math.abs(a.gain)/40)+')" title="'+d.curve[a.first][0]+" 至 "+d.curve[a.last][0]+'">'+pct(a.gain)+'</button>';
    };
    return '<section class="v5-notes"><h4>一分钟看懂 · 完整回测</h4><p>策略比买入持有'+(d.gain>=d.benchmark?"多":"少")+num(Math.abs(d.gain-d.benchmark))+' 个百分点，平均仓位 '+num(m.exposure)+'%。'+
      (rows.length?'最赚钱的一笔占已实现盈利总额 '+(m.concentration==null?"暂无盈利":pct(m.concentration))+'。':'没有模拟成交，请核对交叉和筛选门槛。')+
      '交易成本合计 '+num(m.fees)+' 元。'+(rows.length<6?' 样本很少，不能据此判断策略稳定。':' 仅为样本内结果，留出后续行情再验证。')+'</p>'+
      '<div class="line"><button type="button" id="v5-ai">AI 深度分析 · 填入问题</button>'+(m.worst?jump(m.worst,"查看最差已平仓交易"):"")+'</div>'+
      (m.stress!=null?'<p>稳定性检查 · 交易成本翻倍后收益 '+pct(m.stress)+'，慢线延长 1 日后收益 '+pct(m.slower)+'。各自只改一项，均为同一历史样本。</p>':'')+
      windowReview(m.windows,jump)+
      '<details><summary>哪些条件生效？风险与成本</summary><p>退出次数　'+esc(Object.entries(m.exits).map(([k,n])=>k+" "+n).join("，")||"无")+'　无法成交 '+d.skipped+' 次。单边费率 '+c.cost+'、滑点 '+c.slip+'、卖出税率 '+c.tax+'，单位均为基点。入场预算 '+c.position+'%。</p>'+
      table('夏普|索提诺|卡玛|胜率|平均盈亏比|最长连亏|平均持有|交易成本合计',[[num(m.sharpe),num(m.sortino),num(s.annual!=null&&s.drawdown?s.annual/-s.drawdown:null),pct(m.win),num(m.payoff),m.streak,num(m.duration)+' 日',num(m.fees)+' 元']])+
      '<small>日收益以 252 日、零无风险利率折算。无完整交易、零分母或未满一年需要年化收益时，相应值为 —。按复权单位模拟，非整手成交。开盘无量或个股一字线不成交，不能还原排队、历史税率、真实分红到账或退市样本。</small></details>'+
      '<details><summary>逐笔交易 · 点日期定位</summary>'+table("入场日 / 原因|买价|退出日 / 原因|卖价|持有日|模拟份数|成本（元）|盈亏（元）|收益率|收盘最大浮盈 / 浮亏",rows.map(t=>[jump(t.buy,t.buy)+" "+esc(t.buyReason),num(t.buyPrice,3),t.sell?jump(t.sell,t.sell)+" "+esc(t.sellReason):"未平仓 · 浮动",num(t.sellPrice,3),t.days,num(t.quantity),num(t.buyCost+(t.sellCost||0)),num(t.profit),pct(t.change),pct(t.best)+" / "+pct(t.bottom)]))+'</details>'+
      '<details><summary>年度与月度收益 · 点月份定位</summary><small>按净值连乘，首尾年、月可能不完整。悬停看实际日期，— 表示无记录，缺少交易日时仅计算现有净值。</small>'+
      table("年|全年/区间|"+Array.from({length:12},(_,j)=>j+1+"月").join("|"),Object.keys(m.periods).filter(k=>k.length===4).sort().map(y=>[y,heat(y),...Array.from({length:12},(_,i)=>heat(y+"-"+String(i+1).padStart(2,"0")))]))+'</details></section>';
  }
  function batchView(out,data,c){
    const ok=data.filter(x=>x.detail),same=new Set(ok.map(x=>x.start+x.end)).size<2;
    out.innerHTML='<h3>独立回测 · '+ok.length+' / '+data.length+'</h3><small>每项独立分配模拟本金。指数与板块为研究代理。'+(same?'差额为策略减持有（百分点），下方超额为策略减指数。':'实际起止日不同，已关闭排名。比较图仅按共同交易日重新归一。')+'</small><div id="v5-compare"></div>'+
       (same?sel("v5-order",[["","原始顺序"],["gain","策略收益"],["extra","相对持有"],["dd","最大回撤"],["sharpe","夏普"],["rounds","交易轮次"],["win","胜率"]],""):"")+
       '<div id="batch-table"></div><section id="v5-detail"></section>';
    const maps=ok.map(x=>new Map(x.detail.curve.map(p=>[p[0],p[1]])));
    if(ok.length>1){
      const days=[...maps[0].keys()].filter(d=>maps.every(m=>m.has(d)));
      if(days.length>1){
        const colors=["#cf2234","#2165b4","#be720f","#02856e","#7964b6","#a94170","#855e52","#2a7982"];
        const lines=maps.map(m=>days.map(day=>100*(m.get(day)/m.get(days[0])-1)));
        const draw=()=>{
          const chosen=[...root.querySelectorAll("[data-compare]:checked")].map(b=>+b.dataset.compare);
          const vals=chosen.flatMap(i=>lines[i]),lo=Math.min(0,...vals),range=Math.max(0,...vals)-lo||1;
          $("#v5-lines").innerHTML='<svg class="lab-curve" viewBox="0 0 980 146">'+chosen.map(i=>'<polyline fill="none" stroke-width="2" stroke="'+colors[i]+'" points="'+lines[i].map((v,j)=>30+920*j/(days.length-1)+","+(138-130*(v-lo)/range)).join(" ")+'"/>').join("")+'</svg>';
          $("#v5-lines svg").onpointermove=e=>{
            const rect=e.currentTarget.getBoundingClientRect(),j=Math.max(0,Math.min(days.length-1,Math.round(((e.clientX-rect.left)/rect.width*980-30)/920*(days.length-1))));
            $("#v5-at").textContent=days[j]+"　"+chosen.map(i=>ok[i].name+" "+pct(lines[i][j])).join("　");
          };
        };
        $("#v5-compare").innerHTML='<div class="line">'+ok.map((x,i)=>'<label style="color:'+colors[i]+'"><input type="checkbox" data-compare="'+i+'" '+(i<4?'checked':'')+'>'+esc(x.name)+' '+pct(lines[i].at(-1))+'</label>').join("")+'</div><div id="v5-lines"></div><small>共同交易日首日收盘归一　'+days[0]+' 至 '+days.at(-1)+'</small><p id="v5-at"></p>';
        $("#v5-compare").onchange=draw;draw();
      }else $("#v5-compare").textContent="没有足够共同交易日，不能比较。";
    }
    const pick=i=>{
      const d=data[i].detail;
      $("#v5-detail").innerHTML=studyChart(d,d.config);
      drawStudy(d,d.config);
      root.querySelectorAll("[data-view-detail]").forEach(b=>b.classList.toggle("active",+b.dataset.viewDetail===i));
    };
    const render=()=>{
      const key=$("#v5-order")?.value;
      const sorted=key?data.slice().sort((a,b)=>(b[key]??-Infinity)-(a[key]??-Infinity)):data;
      $("#batch-table").innerHTML=table("标的 / 规则|区间|净值|收益|持有|差额|回撤|夏普|胜率|轮次|复盘",sorted.map(x=>{
        if(x.error)return [esc(x.name),esc(x.error),...Array(9).fill("—")];
        const nav=x.detail.curve.map(r=>r[1]),min=Math.min(...nav),span=Math.max(...nav)-min||1;
        return [esc(x.name)+" "+esc(x.code),x.start+" ~ "+x.end,'<svg width="88" height="28"><polyline fill="none" stroke="#b52035" points="'+nav.map((v,i)=>87*i/(nav.length-1)+","+(26-24*(v-min)/span)).join(" ")+'"/></svg>',pct(x.gain),pct(x.hold),num(x.extra),pct(x.dd),num(x.sharpe),pct(x.win),x.rounds,'<button type="button" data-view-detail="'+data.indexOf(x)+'">查看详情</button>'];
      }));
      root.querySelectorAll("[data-view-detail]").forEach(b=>b.onclick=()=>{pick(+b.dataset.viewDetail);$("#study19").scrollIntoView({block:"start"})});
    };
    render();if($("#v5-order"))$("#v5-order").onchange=render;
    if(ok.length)pick(data.indexOf(ok[0]));
    out.scrollIntoView({block:"start"});
  }
  function studyChart(d, c) {
    const basket = !!d.results,
      a = basket ? d.results[0] : d,
      curve = a.curve;
    const dates = curve.map((r) => r[0]),
      years = [...new Set(dates.map((v) => v.slice(0, 4)))];
    const name = (k) => labData.templates[k][0];
    const tracks = [
      [name(c.kind), "#ce2537", curve.map((r) => r[1]), d.stats[0]],
      [
        basket ? "等权持有" : "买入持有",
        "#2767c0",
        curve.map((r) => r[2]),
        d.stats[1],
      ],
      ...(d.market?[[d.market.name+" · 指数","#d67b12",d.market.values,d.stats[2]]]:[]),
    ];
    if (basket)
      tracks.push([
        name(d.results[1].kind) + " · 默认",
        "#3867d6",
        d.results[1].curve.map((r) => r[1]),
        d.other,
      ]);
    const delta = a.gain - (d.market?.gain||0);
    return `<div id="study19"><h4>${basket?"自选组合":esc(d.label)} · ${esc(name(c.kind))}　${dates[0]} 至 ${dates.at(-1)}</h4>
      <div class="v5-cards">${[["策略收益",pct(a.gain)],["买入持有",pct(a.benchmark??d.stats[1].gain)],[d.market?.name||"指数缺失",pct(d.market?.gain)],["超指数 · 百分点",d.market?num(delta):"—"],["最大回撤",pct(d.stats[0].drawdown)]].map(([title,val])=>'<div>'+esc(title)+'<b class="'+(val.startsWith("-")?"down":val.startsWith("+")?"up":"")+'">'+val+'</b></div>').join("")}</div>
      <small>实际 ${dates.length} 个交易日 · ${!d.market?"指数未覆盖全部日期，已省略对照。":d.market.extra?"缺 "+d.market.extra+" 个指数交易日，仅对齐记录日。":""}${d.index?"指数或板块只作研究代理。":""}${c.begin?"请求 "+esc(c.begin)+" 至 "+esc(c.finish):""}</small>
      <details><summary>完整指标与期末资产 · 初始 ${num(d.capital||100000,0)} 元</summary>
      ${table(
        "同期开盘起算|累计收益|年化收益|最大回撤|期末折算",
        tracks.map(([label, color, v, s]) => [
          '<span style="color:' + color + '">●</span> ' + esc(label),
          pct(s.gain),
          pct(s.annual),
          pct(s.drawdown),
          num((d.capital||100000)/10000 * (1 + s.gain / 100)) + " 万元",
        ]),
      )}
      <small>持有对照扣期初成本。大盘为价格指数，不扣交易费，未满一年不展示年化。价格指数未计入分红。复权序列不另派息。</small></details>
      <h4>${basket ? "组合调仓 · 策略净值 / 成分股复盘" : (d.index ? "指数点位" : c.begin ? "后复权价格" : "前复权价格") + " · 信号与模拟成交"}</h4>
      <div class="line study-key">${basket?sel("v5-component",[["","组合净值"],...d.codes],"")+'<label><input data-component-shade type="checkbox" checked> 浅蓝 · 成分股仓位</label>':'<button type="button" id="study-zoom" aria-pressed="false">放大看日 K</button>'}<b>B</b> 模拟买入 <b>S</b> 模拟卖出 ${basket?"<b>B/S</b> 同日买卖":c.kind==="holder"?"":"<small>空心圆为交叉信号，× 为未成交</small>"} <small id="study-density"></small></div>
      ${basket?"":'<div class="line"><label><input type="checkbox" id="v5-shade" data-toggle="-1" checked> 浅蓝 · 持仓期间</label><label><input type="checkbox" id="v5-marks" data-toggle="-2" checked> 成交标记</label><button type="button" id="v5-reset">恢复完整区间</button><button type="button" id="v5-full">全屏</button><small>点击锁定 / 解锁，滚轮缩放，拖动平移</small></div>'}
      <div class="study-scroll" id="study-fills"></div><div id="study-info" aria-live="polite"></div>
      ${basket?"":'<div id="v5-focus"></div><div class="study-scroll" id="v5-analysis"></div>'}
      <div class="line"><h4>累计收益走势</h4>${sel("study-year",[["","完整区间"],...years],"")}${basket?"":sel("v5-mode",[["pct","累计收益率"],["nav","账户净值"],["cash","资产金额 · 元"],...(d.market?[["excess","相对指数 · 百分点"]]:[]),["log","对数收益"]],"pct")+tracks.map(([n,col],i)=>'<label style="color:'+col+'"><input type="checkbox" data-toggle="'+i+'" checked>'+esc(n)+'</label>').join("")}</div>
      <div id="window-note"></div><div class="study-scroll" id="study-series"></div>
      ${basket?"":'<div class="study-scroll" id="v5-dd"></div><p id="v5-window"></p>'}
      <div id="window-control"></div><button id="window-rerun" type="button">按选区重新回测</button>
      <small>重新回测会重置本金和仓位。右侧标签可突出一条线。</small>
      <div class="line"><button type="button" id="study-prev">上笔</button><input type="range" id="study-cursor" aria-label="查看交易日" min="0" max="${dates.length - 1}" style="flex:1;min-width:100px"><button type="button" id="study-next">下笔</button></div>${replayNotes(d)}${riskPanel(d)}</div>`;
  }
  function drawStudy(d, c) {
    const basket = !!d.results,
      a = basket ? d.results[0] : d,
      dates = a.curve.map((v) => v[0]),
      map = new Map(dates.map((v, i) => [v, i]));
    const tracks = [
      a.curve.map((r) => r[1]),
      a.curve.map((r) => r[2]),
      ...(d.market?[d.market.values]:[]),
    ];
    if (basket) tracks.push(d.results[1].curve.map((r) => r[1]));
    const colors = ["#ce2537", "#2767c0", "#d67b12", "#3867d6"];
    const labels = [
      labData.templates[c.kind][0],
      basket ? "等权持有" : "买入持有",
      ...(d.market?[d.market.name]:[]),
    ];
    if (basket) labels.push(labData.templates[d.results[1].kind][0]+"·默认");
    const original=tracks.slice();
    let prices = basket ? original[0] : d.prices.map((v) => v[1]);
    const events = new Map(),
      signals = new Map(basket ? [] : d.crosses);
    if (basket) {
      for (const [signal, date, , , deals, buys, sells] of a.ledger)
        if (deals)
          events.set(map.get(date), [
            buys.length && sells.length ? 0 : buys.length ? 1 : -1,
            prices[map.get(date)],
            "信号 " +
              signal +
              (buys.length ? "　买入 " + buys.join("、") : "") +
              (sells.length ? "　卖出 " + sells.join("、") : ""),
          ]);
    } else
      for (const [signal, date, type, p] of d.trades)
        events.set(map.get(date), [
          type === "进入" ? 1 : -1,
          p,
          signal +
            " " +
            (d.reasons[events.size] || signals.get(signal) || "公告") +
            " → " +
            date +
            " 模拟" +
            (type === "进入" ? "买入" : "卖出") +
            " " +
            num(p, 3),
        ]);
    const slider = $("#study-cursor"),
      year = $("#study-year");
    let l = 0,
      r = dates.length - 1;
    const left=94, right=838, top=34, bottom=246;
    const X=i=>r===l?(left+right)/2:left+(right-left)*(i-l)/Math.max(1,r-l);
    const hidden=new Set();
    let pinned=false,mode="pct",drag=null,blockClick=false;
    const extra=$("#v5-analysis");
    const plot=(data,hue,Y)=>'<polyline fill="none" stroke="'+hue+'" stroke-width="1.6" points="'+data.slice(l,r+1).map((v,i)=>v==null?"":X(l+i)+","+Y(v)).join(" ")+'"/>';
    function addons(){
      if(!extra)return;
      const first=original[0],base=l?first[l-1]:1;
      let peak=base,lowest=0;
      const dd=first.map((v,i)=>{if(i<l||i>r)return null;peak=Math.max(peak,v);const x=100*(v/peak-1);lowest=Math.min(lowest,x);return x});
      const y=v=>12+82*v/(lowest||-1);
      const shell=(content,title)=>'<svg class="lab-curve" viewBox="0 0 1100 110"><path d="M94 12H838M94 94H838" stroke="#d4dce9"/>'+content+'<text x="880" y="52">'+esc(title)+'</text><path d="M0 0V104" class="study-line" stroke="#75849a" stroke-dasharray="3 3"/></svg>';
      const vols=d.states.map(s=>s[3]),max=Math.max(1,...vols.slice(l,r+1));
      const bars=(values,Y)=>values.slice(l,r+1).map((v,j)=>'<path d="M'+X(j+l)+' '+Y(0)+'V'+Y(v)+'" stroke="'+((values===vols?d.prices[j+l][1]-d.prices[j+l][0]:v)>=0?"#cd2635":"#087a58")+'" stroke-width="'+Math.min(7,500/(r-l+1))+'"/>').join("");
      let ind=shell(bars(vols,v=>94-v/max*82),"成交量 · 源单位");
      if(c.kind==="macd"){
        const span=Math.max(.00001,...d.ind.slice(l,r+1).flat().map(Math.abs)),Y=v=>54-44*v/span;
        ind+=shell(bars(d.ind.map(t=>t[2]),Y)+plot(d.ind.map(t=>t[0]),"#245cbd",Y)+plot(d.ind.map(t=>t[1]),"#d68117",Y),"DIF 蓝 / DEA 橙");
      }
      extra.innerHTML=ind;
      $("#v5-dd").innerHTML=shell(plot(dd,"#4066a1",y),"区间回撤 "+pct(lowest));
      $("#v5-window").textContent="区间内模拟成交 "+[...events.keys()].filter(i=>i>=l&&i<=r).length+" 次　最高净值 "+num(peak,4)+"　最大回撤 "+pct(lowest);
      for(const node of root.querySelectorAll("#v5-analysis svg,#v5-dd svg")){
        node.onpointermove=node.onclick=e=>{
          if(e.type==="pointermove"&&pinned)return;
          const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(node.getScreenCTM().inverse());
          if(e.type==="click")pinned=!pinned;
          focus(Math.round(l+(p.x-left)*(r-l)/(right-left)))
        }
      }
    }
    function controls(){
      if(!extra)return;
      const box=$("#study19"),m=d.diagnostics;
      $("#v5-ai").onclick=()=>ask("请仅依据这些历史模拟结果解释盈亏、成本与过拟合风险，勿编造未提供的数字或预测未来。"+JSON.stringify({标的:d.code,起止:[d.start,d.end],策略:c.kind,收益百分比:d.gain,持有收益百分比:d.benchmark,回撤百分比:d.drawdown,成本元:m.fees,退出次数:m.exits,胜率百分比:m.win}));
      $("#v5-reset").onclick=()=>{pinned=false;setSpan(0,dates.length-1)};
      $("#v5-full").onclick=()=>document.fullscreenElement?document.exitFullscreen():box.requestFullscreen?.();
      $("#v5-mode").onchange=e=>{mode=e.target.value;redraw(l,r)};
      for(const b of box.querySelectorAll("[data-jump]"))b.onclick=()=>{
        const i=map.get(b.dataset.jump);setSpan(Math.max(0,i-35),i+35);focus(i);pinned=true;$("#study-fills").scrollIntoView({block:"center"});
      };
      for(const b of box.querySelectorAll("[data-month]"))b.onclick=()=>{
        const a=m.periods[b.dataset.month];setSpan(a.first,a.last);$("#study-fills").scrollIntoView({block:"center"});
      };
      for(const b of box.querySelectorAll("[data-toggle]"))b.onchange=()=>{const j=+b.dataset.toggle;if(j>=0){if(b.checked)hidden.delete(j);else hidden.add(j)}redraw(l,r)};
      for(const el of [upper,lower]){
        el.onwheel=e=>{
          if(e.ctrlKey)return;
          e.preventDefault();
          const f=Math.min(1,Math.max(0,((e.clientX-el.firstChild.getBoundingClientRect().left)/el.firstChild.getBoundingClientRect().width*1100-left)/(right-left)));
          const size=Math.min(dates.length-1,Math.max(4,Math.round((r-l)*(e.deltaY>0?1.32:.74))));
          const i=Math.max(0,Math.min(dates.length-1-size,Math.round(l+f*(r-l-size))));
          setSpan(i,i+size);
        };
        el.onpointerdown=e=>{blockClick=false;drag=[e.clientX,l,r]};
        el.addEventListener("pointermove",e=>{
          if(!drag||!e.buttons||Math.abs(e.clientX-drag[0])<5)return;
          blockClick=true;
          const size=drag[2]-drag[1],i=Math.max(0,Math.min(dates.length-1-size,drag[1]-Math.round((e.clientX-drag[0])*size/(el.clientWidth*.68))));
          if(i!==l)setSpan(i,i+size)
        });
        el.onpointerup=el.onpointercancel=()=>drag=null;
      }
    }
    const amount=(j,i)=>mode==="cash"?num(tracks[j][i]*d.capital,0):mode==="nav"?num(tracks[j][i],4):mode==="excess"?num((tracks[j][i]-1)*100):pct((tracks[j][i]-1)*100);
    const tradeColors={1:"#ca2438","-1":"#087a58",0:"#355fbb"};
    const badge=dir=>dir===1?"B":dir===-1?"S":"B/S";
    let lineY,fillY,zoom=false,from=0,to=0,candles=false;
    const zoomButton=$("#study-zoom");
    let component="";
    if(basket&&$("#v5-component")) {
      $("#v5-component").onchange=()=>{
        component=$("#v5-component").value;
        if(!component)return drawStudy(d,c);
        d.prices=d.assets[component];prices=d.prices.map(v=>v[1]);
        events.clear();
        for(const [signal,day,,,,buys,sells] of a.ledger){
          const dir=buys.includes(component)?1:sells.includes(component)?-1:0;
          if(!dir)continue;
          const i=map.get(day),p=d.prices[i][0];
          events.set(i,[dir,p,signal+" → "+day+" "+component+(dir===1?" 买入 / 加仓 ":" 卖出 / 减仓 ")+num(p,3)])
        }
        redraw(l,r)
      };
      $("[data-component-shade]").onchange=()=>redraw(l,r)
    }
    const anchor=(i,dir,v)=>{
      if(!candles||dir===0)return fillY(v);
      const [open,close,high,low]=d.prices[i];
      return fillY(dir===1?low??Math.min(open,close):high??Math.max(open,close))
    };
    function zoomAround(i){
      l=Math.max(from,Math.min(to-60,i-30));
      r=Math.min(to,l+60);setSpan(l,r,false);
      scaleWindow();paint($("#study-series"),tracks,false);
      paint($("#study-fills"),[prices],true)
    }
    if(zoomButton)zoomButton.onclick=()=>{
      const i=Number(slider.value);
      zoom=!zoom;
      zoomButton.textContent=zoom?"返回区间走势":"放大看日 K";
      zoomButton.setAttribute("aria-pressed",String(zoom));
      if(zoom){zoomAround(i);focus(i)}else{redraw(from,to);focus(i)}
    };
    function focus(i){
      if(zoom&&(i<l||i>r))zoomAround(i);
      i=Math.min(r,Math.max(l,i));
      slider.value=i;
      const event=events.get(i);
      if(extra){
        const [o,cl,h,lo]=d.prices[i],s=d.states[i],ind=d.ind[i],deal=d.ledger.find(t=>t.buy<=dates[i]&&(!t.sell||dates[i]<=t.sell));
        $("#v5-focus").textContent=(pinned?"已锁定 · ":"")+"开 "+num(o,3)+"　高 "+num(h,3)+"　低 "+num(lo,3)+"　收 "+num(cl,3)+"　涨跌 "+pct(i?100*(cl/prices[i-1]-1):null)+"　量 "+num(s[3],0)+"　成交额 "+(s[4]==null?"—":num(s[4]/1e4)+" 万元")+"　仓位 "+num(s[0],1)+"%　净值 "+num(original[0][i],4)+"　回撤 "+pct(s[2])+
          (ind?(c.kind==="macd"?"　DIF / DEA / 柱 ":"　快 / 慢均线 ")+ind.slice(0,c.kind==="ma"?2:3).map(x=>num(x,4)).join(" / "):"")+
          (deal?"　#"+(d.ledger.indexOf(deal)+1)+" "+deal.buy+" "+deal.buyReason+" → "+(deal.sell||"未平仓")+" "+(deal.sellReason||"")+"　整笔 "+num(deal.profit)+" 元 "+pct(deal.change)+"　"+deal.days+" 日 · "+num(deal.quantity)+" 份 · 成本 "+num(deal.buyCost+(deal.sellCost||0))+" 元":"")
        root.querySelectorAll(".v5-held[data-buy]").forEach(el=>el.style.opacity=el.dataset.buy===deal?.buy?".18":".10");
        root.querySelectorAll(".v5-notes [data-jump]").forEach(el=>el.closest("tr")?.classList.toggle("v5-hit",el.dataset.jump===deal?.buy||el.dataset.jump===deal?.sell));
        const blocked=d.blocked?.find(row=>row[0]===dates[i]);if(blocked)$("#v5-focus").textContent+="　未成交 · "+blocked.slice(1).join(" ");
      }
      $("#study-info").textContent=dates[i]+"　"+tracks.map((t,j)=>labels[j]+" "+amount(j,i)).join("　")+
        (component?"　"+component+" 收盘 "+num(prices[i],3)+" 权重 "+pct(a.allocation[component][i]):basket?"":"　收盘 "+num(prices[i],3))+(signals.has(dates[i])?"　"+signals.get(dates[i])+" 信号":"")+(event?"　"+event[2]:"");
      for(const v of root.querySelectorAll(".study-line"))v.setAttribute("transform","translate("+X(i)+" 0)");
      $("#study-dots").innerHTML=tracks.map((t,j)=>hidden.has(j)?"":'<circle cx="'+X(i)+'" cy="'+lineY(t[i])+'" r="4" fill="'+colors[j]+'" stroke="white" stroke-width="1.5"/>').join("");
      const price=event?event[1]:prices[i];
      $("#study-active").innerHTML=event&&(basket||$("#v5-marks").checked)?marker(i,event,true):'<circle cx="'+X(i)+'" cy="'+fillY(price)+'" r="4" fill="#2767c0" stroke="white"/>';
      $("#study-date").textContent=dates[i];
      $("#study-side").textContent=event?badge(event[0])+"  "+(event[0]===1?"模拟买入":event[0]===-1?"模拟卖出":"同日买卖"):"当日无成交";
      $("#study-side").style.fill=event?tradeColors[event[0]]:"#687d95";
      $("#study-price").textContent=(basket&&!component?"组合净值":event?"模拟开盘":"收盘")+"   "+num(price,3);
      $("#study-signal").textContent=event?"信号日  "+event[2].match(/\d{4}-\d{2}-\d{2}/)[0]:signals.get(dates[i])||"";
    }
    function marker(i,[dir,v,txt],active=false,dot=false){
      const x=X(i),y=fillY(v),color=tradeColors[dir],w=dir===0?34:20;
      const sign=dir===-1?-1:1;const offset=anchor(i,dir,v)-y+sign*22;
      return `<g class="study-mark" data-index="${i}" transform="translate(${x} ${y})"><title>${esc(txt)}</title>
      <circle r="${dot?2.3:3.2}" stroke="white" stroke-width=".8" fill="${color}"/>
      ${dot?"":`<path d="M0 0V${offset-sign*12}" stroke="${color}" stroke-width="1.3" stroke-dasharray="2 1"/>
      <path d="M-5 ${offset-sign*9}H5L0 ${offset-sign*15}Z" fill="${color}"/>
      <rect x="${-w/2}" y="${offset-10}" width="${w}" height="20" rx="4" fill="${color}" stroke="white" stroke-width="${active?2:1}"/>
      <text x="0" y="${offset+4.6}" text-anchor="middle" style="fill:white;font-size:14px;font-weight:750">${badge(dir)}</text>`}</g>`;
    }
    function endLabels(Y){
      const ends=tracks.map((t,j)=>({j,y:Y(t[r])})).sort((a,b)=>a.y-b.y);
      let last=-16;
      for(const p of ends){p.slot=Math.max(p.y,last+44);last=p.slot}
      let next=bottom+44;
      for(const p of ends.slice().reverse()){p.slot=Math.min(p.slot,next-44);next=p.slot}
      return ends.filter(p=>!hidden.has(p.j)).map(({j,y,slot})=>{
        const col=colors[j],x=X(r);
        return `<g data-track="${j}" class="study-tag" tabindex="0" role="button" aria-pressed="false" aria-label="突出显示${esc(labels[j])}">
        <path d="M${x} ${y} H${right+5} L${right+32} ${slot} H${right+43}" fill="none" stroke="${col}" stroke-width="1.6"/>
        <circle cx="${x}" cy="${y}" r="4" fill="${col}" stroke="white"/>
        <rect x="881" y="${slot-18}" width="213" height="36" rx="7" fill="${col}" fill-opacity=".085" stroke="${col}" stroke-opacity=".32"/>
        <rect x="881" y="${slot-13}" width="4" height="26" rx="2" fill="${col}"/>
        <text x="893" y="${slot+5}" style="fill:${col};font-weight:650;font-size:14px">${esc(labels[j])}</text>
        <text x="1085" text-anchor="end" y="${slot+5}" style="fill:${col};font-weight:750;font-size:15px">${amount(j,r)}</text></g>`
      }).join("");
    }
    function paint(el,series,fills){
      const values=series.flatMap((t,j)=>!fills&&hidden.has(j)?[]:t.slice(l,r+1));if(!values.length)values.push(1);
      const visible=[...events].filter(([i])=>i>=l&&i<=r);
      if(fills){
        for(const [,v] of visible)values.push(v[1]);
        candles=!basket||!!component;
        if(candles&&!basket&&c.kind==="ma")for(const row of d.ind.slice(l,r+1))values.push(row[0],row[1]);
        if(candles)for(const row of d.prices.slice(l,r+1))for(const v of row)if(v!=null)values.push(v);
      }
      const min=Math.min(...values),span=Math.max(...values)-min||1;
      const Y=v=>bottom-(bottom-top)*(v-min)/span;
      if(fills)fillY=Y;else lineY=Y;
      let svg='<svg viewBox="0 0 1100 300" class="lab-curve" role="group" aria-label="'+(fills?"模拟交易标记":"收益走势")+'">';
      for(let j=0;j<=4;j++){
        const v=min+span*j/4,y=Y(v),i=Math.round(l+(r-l)*j/4);
        svg+=`<path stroke="#9daec047" d="M${left} ${y}H${right}"/><text x="84" text-anchor="end" y="${y+4}">${fills?num(v,2):mode==="nav"?num(v,3):mode==="cash"?num(v*d.capital,0):num((v-1)*100,1)+"%"}</text>`;
        if(!j||i>Math.round(l+(r-l)*(j-1)/4))svg+='<text text-anchor="middle" x="'+X(i)+'" y="292">'+dates[i]+'</text>'
      }
      if(fills&&candles){
        if(component&&$("[data-component-shade]").checked){
          for(let i=l;i<=r;i++)if(a.allocation[component][i]>1e-7)svg+='<rect class="v5-held" x="'+X(i)+'" y="18" height="245" fill="#2878dc" width="'+(i===r?1:X(i+1)-X(i))+'" opacity="'+(.075+.08*a.allocation[component][i]/100)+'"/>';
        }
        if(!basket&&$("#v5-shade").checked)for(const t of d.ledger){
          const a=map.get(t.buy),b=t.sell?map.get(t.sell):dates.length-1;
          if(a>r||b<=l)continue;
          svg+='<rect class="v5-held" data-buy="'+t.buy+'" x="'+X(Math.max(l,a))+'" width="'+Math.max(2,X(Math.min(r,b))-X(Math.max(l,a)))+'" y="18" height="245" fill="#2878dc" opacity=".1"/>'
        }
        const width=Math.min(10,(right-left)/Math.max(1,r-l)*.68);
        for(let i=l;i<=r;i++){
          const [o,c,h,low]=d.prices[i],x=X(i),color=c>=o?"#cd2635":"#087a58";
          svg+=`<g class="study-candle" data-index="${i}"><title>${dates[i]} 开 ${num(o,3)} 收 ${num(c,3)} 高 ${num(h,3)} 低 ${num(low,3)}</title>
          ${h!=null&&low!=null?'<path d="M'+x+' '+Y(h)+'V'+Y(low)+'" stroke="'+color+'"/>':""}
          <rect x="${x-width/2}" width="${width}" y="${Y(Math.max(o,c))}" height="${Math.max(1,Math.abs(Y(o)-Y(c)))}" fill="${c>=o?"white":color}" stroke="${color}"/></g>`
        }
        if(!basket&&c.kind==="ma")svg+=plot(d.ind.map(t=>t[0]),"#245cbd",Y)+plot(d.ind.map(t=>t[1]),"#d68117",Y);
      }else for(let j=series.length-1;j>=0;j--){
        if(!fills&&hidden.has(j))continue;
        const points=series[j].slice(l,r+1).map((v,k)=>X(k+l).toFixed(2)+","+Y(v).toFixed(2)).join(" ");
        svg+=`<polyline data-series="${j}" fill="none" stroke="${fills?"#687d95":colors[j]}" stroke-width="${fills?1.6:j===0?2.3:1.9}" points="${points}"/>`
      }
      svg+='<path class="study-line" d="M0 15V266" stroke="#75849a" stroke-dasharray="4 3" pointer-events="none"/>';
      if(fills){
        const crowded=visible.length>45;
        $("#study-density").textContent=crowded?"成交较密，部分标记简化为圆点。可选单年放大，或逐笔查看。":"";
        if(candles&&d.prices.slice(l,r+1).some(row=>row[2]==null||row[3]==null))$("#study-density").textContent="部分日线高低点未核实，仅绘制开收盘实体。";
        if(!crowded)for(const [day,kind] of signals){
          const i=map.get(day);
          if(i>=l&&i<=r)svg+=`<circle cx="${X(i)}" cy="${Y(prices[i])}" r="3" stroke="${kind==="金叉"?"#ce2537":"#138060"}" fill="white"><title>${day} ${kind}</title></circle>`
        }
        if(!basket)for(const [day,signal,side,why] of d.blocked||[]){
          const i=map.get(day);
          if(i>=l&&i<=r)svg+='<text data-index="'+i+'" x="'+X(i)+'" y="22" fill="#66789a">×<title>'+esc(day+" "+side+"未成交 "+why)+'</title></text>';
        }
        const placed=[];
        let dots="",badges="";
        for(const [i,e] of visible){
          const x=X(i),y=anchor(i,e[0],e[1])+(e[0]===-1?-22:22);
          if(placed.some(([a,b])=>Math.abs(a-x)<(crowded?55:35)&&Math.abs(b-y)<(crowded?45:22)))dots+=marker(i,e,false,true);
          else {placed.push([x,y]);badges+=marker(i,e)}
        }
        svg+=(basket||$("#v5-marks").checked?dots+badges:"")+'<g id="study-active" pointer-events="none"></g><rect x="881" y="65" width="213" height="148" rx="10" fill="#8192ae12" stroke="#8192ae44"/><text id="study-date" x="898" y="94"/><text id="study-side" x="898" y="126" style="font-weight:750;font-size:19px"/><text id="study-price" x="898" y="159"/><text id="study-signal" x="898" y="188"/>';
      }else svg+='<g id="study-dots" pointer-events="none"></g>'+endLabels(Y);
      el.innerHTML=svg+"</svg>";
      const chart=el.firstChild;
      if(!fills){
        let locked=null;
        const highlight=j=>{
          for(const path of chart.querySelectorAll("[data-series]"))path.style.opacity=j===null||path.dataset.series===j?1:.13;
          for(const tag of chart.querySelectorAll("[data-track]")){
            tag.style.opacity=j===null||tag.dataset.track===j?1:.5;
            tag.setAttribute("aria-pressed",String(tag.dataset.track===locked))
          }
        };
        for(const tag of chart.querySelectorAll("[data-track]")){
          tag.onpointerenter=tag.onfocus=()=>highlight(tag.dataset.track);
          tag.onpointerleave=tag.onblur=()=>highlight(locked);
          tag.onclick=()=>{locked=locked===tag.dataset.track?null:tag.dataset.track;highlight(locked)};
          tag.onkeydown=e=>{if(["Enter"," "].includes(e.key)){e.preventDefault();tag.onclick()}}
        }
      }
      chart.onpointermove=chart.onclick=e=>{
        if((e.type==="pointermove"&&(pinned||e.buttons))||blockClick)return;
        if(e.type==="click"&&!basket&&!e.target.closest("[data-track]"))pinned=!pinned;
        if(e.target.closest("[data-track]"))return;
        const mark=e.target.closest("[data-index]");
        if(mark&&!basket&&!candles&&e.type==="click"){
          focus(+mark.dataset.index);
          zoomButton.click();
          return;
        }
        if(mark){
          focus(+mark.dataset.index);
          if(e.type==="click"&&!basket&&mark.classList.contains("study-mark")){
            const row=$(".v5-notes tr.v5-hit");if(row){row.closest("details").open=true;row.closest(".grid-scroll").scrollTop=row.offsetTop}
          }
          return
        }
        const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(chart.getScreenCTM().inverse());
        if(p.x>=left&&p.x<=right)focus(Math.round(l+(p.x-left)*(r-l)/(right-left)))
      }
    }
    function scaleWindow(){
      const scaled=original.map(v=>l===0?v:v.map(x=>x/v[l-1]));
      scaled.forEach((v,j)=>{tracks[j]=mode==="excess"?v.map((x,i)=>1+x-scaled[2][i]):mode==="log"?v.map(x=>1+Math.log(x)):mode==="cash"||mode==="nav"?original[j]:v});
      addons();
      $("#window-note").textContent=dates[l]+" 至 "+dates[r]+"　"+(l===0?"从模拟期初起算":"沿用此前持仓，收益从前一收盘起算")+" · "+(r-l+1)+" 个交易日";
      $("#window-rerun").disabled=r-l<19;
    }
    const setSpan=timeWindow($("#window-control"),dates,original[0],(i,j)=>{
      year.value="";zoom=false;
      if(zoomButton){zoomButton.textContent="放大看日 K";zoomButton.setAttribute("aria-pressed","false")}
      redraw(i,j)
    });
    bindRisk(d,dates,original,setSpan);
    $("#window-rerun").onclick=()=>{
      if(Object.entries(labConfig).some(([k,v])=>$("#lab-"+k)&&$("#lab-"+k).value.trim()!==v)){note.textContent="参数已修改，请先重新运行。";return}
      $("#lab-begin").value=dates[l];$("#lab-finish").value=dates[r];
      if($("#v5-detail")){
        labConfig={...labConfig,begin:dates[l],finish:dates[r]};
        bridge("labBatch",labConfig)
      }else {
        labConfig={...labConfig,begin:dates[l],finish:dates[r]};
        bridge(basket?"labPortfolio":"labReplay",labConfig)
      }
    };
    function redraw(i0,i1) {
      l = dates.findIndex((v) => v.startsWith(year.value));
      r = dates.length - 1;
      while (r > l && !dates[r].startsWith(year.value)) r--;
      if(i0!=null){l=i0;r=i1}
      from=l;to=r;
      setSpan(l,r,false);scaleWindow();
      const hasTrades=[...events.keys()].some(i=>i>=l&&i<=r);
      $("#study-prev").disabled=$("#study-next").disabled=!hasTrades;
      slider.min = l;
      slider.max = r;
      paint($("#study-series"), tracks, false);
      paint($("#study-fills"), [prices], true);
      focus([...events.keys()].filter((i) => i >= l && i <= r).at(-1) ?? r);
    }
    const upper=$("#study-series"),lower=$("#study-fills");
    controls();
    const scrolls=[upper,lower,extra,$("#v5-dd")].filter(Boolean);
    for(const el of scrolls)el.onscroll=()=>scrolls.forEach(v=>{if(v!==el&&v.scrollLeft!==el.scrollLeft)v.scrollLeft=el.scrollLeft});
    slider.oninput = () => focus(+slider.value);
    year.onchange = ()=>{
      zoom=false;
      if(zoomButton){zoomButton.textContent="放大看日 K";zoomButton.setAttribute("aria-pressed","false")}
      redraw();
    };
    for (const dir of [-1, 1])
      $(dir === 1 ? "#study-next" : "#study-prev").onclick = () => {
        const selected = [...events.keys()].filter((i) => i >= from && i <= to);
        if (!selected.length) return;
        if (dir < 0) selected.reverse();
        focus(
          selected.find((i) => dir * (i - slider.value) > 0) ?? selected[0],
        );
      };
    redraw();
  }
  function showPortfolio(d, c) {
    const [a, b] = d.results,
      t = (k) => labData.templates[k][0],
      delta = a.gain - a.benchmark;
    const recap =
      t(a.kind) +
      "在这段历史中比等权持有" +
      (delta >= 0 ? "高" : "低") +
      num(Math.abs(delta)) +
      "个百分点。三个时段中有 " +
      a.periods.filter((p) => p[2] > p[3]).length +
      " 段超过对照。";
    const question =
      "请用大白话解释以下历史组合实验的风险和局限，提出可验证的改进，不预测收益。" +
      recap +
      "区间 " +
      a.curve[0][0] +
      " 至 " +
      a.curve.at(-1)[0] +
      "，样本数 " +
      d.codes.length +
      "，策略收益 " +
      pct(a.gain) +
      "，最大回撤 " +
      pct(a.drawdown) +
      "，成本翻倍后 " +
      pct(a.stress) +
      "。";
    return (
      "<h3>组合实验 · " +
      a.curve[0][0] +
      " 至 " +
      a.curve.at(-1)[0] +
      "</h3><p>" +
      recap +
      "</p>" +
      table(
        "对比|区间收益|最大回撤|成本翻倍后收益|未成交笔数",
        d.results.map((x, i) => [
          t(x.kind) + (i ? " · 默认参数" : " · 当前参数"),
          pct(x.gain),
          pct(x.drawdown),
          pct(x.stress),
          x.skips,
        ]),
      ) +
      studyChart(d, c) +
      table(
        "分段起点|分段终点|当前策略|对比策略|等权持有",
        a.periods.map((p, i) => [
          p[0],
          p[1],
          pct(p[2]),
          pct(b.periods[i][2]),
          pct(p[3]),
        ]),
      ) +
      "<p>当前自选池 " +
      esc(d.codes.join("、")) +
      "。使用今天的名单回看过去，存在选样偏差。每 " +
      esc(c.step) +
      " 个交易日按前一日排名选择最多 " +
      esc(c.top) +
      " 只，次日开盘等权调整，无匹配则尝试清仓。</p>" +
      "<small>" +
      (c.begin ? "腾讯后复权" : "前复权") +
      "、允许零碎份额，单边成本 " +
      esc(c.cost) +
      " 基点，无量或一字线不成交。对照为期初均分资金持有，遇一字线或无量顺延建仓，仅扣初始成本。未模拟完整交易限制，三个分段为同一历史区间，不是独立验证。</small>" +
      "<details><summary>当前策略调仓明细</summary>" +
      table(
        "信号日|调仓日|目标|调整后持仓|成交笔数|买入 / 加仓|卖出 / 减仓",
        a.ledger.map((r) => [
          r[0],
          r[1],
          esc(r[2].join("、") || "空仓"),
          esc(r[3].join("、") || "空仓"),
          r[4],
          esc(r[5].join("、") || "—"),
          esc(r[6].join("、") || "—"),
        ]),
      ) +
      "</details>" +
      btn("让 AI 解读风险 · 先预览", "labExplain", question)
    );
  }
  let labData, labConfig;
  function laboratory(task, data) {
    if(task==="labLookup"){
      if($("#v5-found"))renderChoices($("#v5-found"),data);
      return;
    }
    if (task === "labDraft") {
      editLab(data);
      $("#draft-status").textContent="AI 草稿已填入。请核对规则，再手动保存或运行。";
      if($("#lab-single"))$("#lab-single").open=true;
      $("#lab-form details").open = true;
      note.textContent =
        "模型草稿已填入，请核对条件与默认参数，没有保存或执行。";
      return;
    }
    if (task === "lab" || task === "labSave" || task === "labDelete") {
      labData = data;
      const initial =
        task === "labSave" ? labConfig : data.saved[0] || { kind: "quality" };
      main.innerHTML = `<div class="lab-head"><small>策略实验室　/　仅模拟，无下单功能</small><h3>先选一种研究方法</h3>
        <p>选模板后可直接运行筛选。想看两种策略过去表现如何？试试双均线或 MACD。</p><div class="line">${Object.entries(
          data.templates,
        )
          .map(([k, v]) => btn(v[0], "recipe", k))
          .join("")}</div></div>
        <div class="lab-area"><section id="lab-form"></section><section id="lab-guide">
        <h3>自定义策略</h3><p>写下你的规则，或点示例后改数字。</p>
<textarea rows="3" aria-label="策略描述" id="lab-sentence" maxlength="180" placeholder="至少2连板，炸板不超过1次"></textarea>
<div class="line" id="strategy-examples"><button type="button">连板观察</button><button type="button">双均线</button><button type="button">MACD 短线</button><button type="button">机构持仓</button></div>
<div class="line">${btn("填入条件","parseLab","","active")}${btn("让 AI 起草","labDraft")}</div>
<p id="draft-status" role="status">本地识别示例句式，数字可以改。只有点「让 AI 起草」才发送描述给默认模型，可能收费。</p>
<div id="rule-preview"></div><small>AI 仅填写已有模板支持的条件，请先核对，未配置模型可用本地填入。筛选 ≠ 回测。</small>
<h3>我的策略</h3>${data.saved.map((v, i) => btn(v.name, "restore", i)).join(" ") || "调整条件后点保存，下次可以直接使用。"}
        <p>入门建议先用盈利质量熟悉筛选，再用双均线练习回放。模板仅为研究示例，未按历史收益挑选。</p>
        <small>以下结果根据历史或延迟数据计算，仅供研究参考，不构成投资建议。排名不预测明日收益，也不保证成交。</small></section></div>
        <div id="lab-results"></div>`;
      const examples=["至少2连板，炸板不超过1次","5日上穿20日买入，下穿卖出","MACD 金叉买入，死叉卖出，最多持有 5 天，止损 3%，止盈 6%","中央汇金持仓达到3%进入，降至1%退出"];
      $("#strategy-examples").querySelectorAll("button").forEach((b,i)=>b.onclick=()=>{
        $("#lab-sentence").value=examples[i];$("#lab-sentence").focus();
        $("#draft-status").textContent="这是示例，可直接改数字。点击填入条件生成草稿。";
      });
      $("#lab-sentence").oninput=()=>$("#draft-status").textContent="描述已修改，点击填入条件或让 AI 起草。";
      let last;
      try{last=JSON.parse(sessionStorage.getItem("ko-lab-last"))}catch{}
      editLab(task==="lab"&&last&&Object.hasOwn(data.templates,last.kind)?last:initial);
      if (task !== "lab")
        note.textContent =
          task === "labSave" ? "已保存到当前账号" : "策略已删除";
      return;
    }
    const out = $("#lab-results"),
      c = labConfig,
      t = labData.templates[c.kind];
    if (
      !out ||
      Array.from($("#lab-form").querySelectorAll("input,select")).some(
        (el) => el.value.trim() !== c[el.id.slice(4)],
      )
    ) {
      note.textContent = "条件已更改，请重新运行";
      return;
    }
    if (["labPortfolio", "labCapture", "labHistory"].includes(task)) {
      out.innerHTML =
        task === "labPortfolio" ? showPortfolio(data, c) : showHistory(data);
      if (task === "labPortfolio") drawStudy(data, c);
      out.scrollIntoView({ block: "start" });
      return;
    }
    if(task==="labBatch")return batchView(out,data,c);
    if (task === "labScan") {
      out.innerHTML =
        `<h3>${esc(c.name)} · 下一交易日观察顺序</h3><p>${esc(data.summary)}</p>
      <p>基础样本 ${data.base} · 符合条件 ${data.total} · 最多展示 100 条。分数为入围组内各项百分位按权重加权，分数越高越符合偏好。单个样本记 50 分。</p>` +
        table(
          "序号|证券|匹配分|" +
            t
              .slice(1, 4)
              .map((label) => label.replace("上限", ""))
              .join("|") +
            "|各项得分贡献|入围依据与日期|操作",
          data.rows.map((r, i) => [
            i + 1,
            c.kind === "etf"
              ? esc(r.name + " " + r.code)
              : link(r.code, r.name),
            num(r.score),
            ...r.values.map((x) => num(x, 3)),
            r.parts.map((x) => num(x)).join(" + "),
            esc(r.reason) +
              " · 贡献最高：" +
              esc(
                t[1 + r.parts.indexOf(Math.max(...r.parts))].replace(
                  "上限",
                  "",
                ),
              ),
            ["ma", "macd", "holder"].includes(c.kind)
              ? btn("回放", "replayPick", r.code)
              : "仅筛选",
          ]),
        );
    } else {
      const exits = data.trades.filter((v) => v[2] === "退出").length;
      out.innerHTML =
        `<h3>${esc(data.label)} ${esc(data.code)} · ${esc(c.name)}　${data.start} 至 ${data.end}</h3>
      <div class="line"><strong>策略 ${pct(data.gain)}</strong>　持有对照 ${pct(data.benchmark)}　最大回撤 ${pct(data.drawdown)}　完成 ${exits} 轮　期末${data.holding ? "持仓" : "空仓"}</div>
      ${studyChart(data, c)}
      <p>策略比持有对照${data.gain >= data.benchmark ? "高" : "低"} ${num(Math.abs(data.gain - data.benchmark))} 个百分点。 ${exits < 5 ? "完整交易过少，不能据此判断策略有效。" : ""}</p>
      <small>${data.index ? "指数仅按开收盘点位模拟，不能直接交易。" : c.begin ? "腾讯后复权日线。" : "前复权日线。"}期初空仓。信号后的下一个有记录交易日开盘按设定仓位尝试成交，单边成本 ${esc(c.cost)} 基点（${num(+c.cost / 100, 3)}%）。无量或个股一字线未成交 ${data.skipped} 次。未模拟整手、完整涨跌停队列或保证成交，期末按收盘估值。权重和股票范围只用于筛选排名，不改变单股回放。</small>` +
        (data.signals !== null
          ? "<p>区间内有 " +
            data.signals +
            " 次有效披露。只在公告后使用可见数据，消息缺失不默认卖出。第三方历史记录可能被修订。</p>"
          : "") +
        (data.original?'<h4>同一标的、同一区间 · 加退出条件前后</h4>'+table("规则|收益率|最大回撤|完整交易",[
          ["仅按交叉退出",pct(data.original.gain),pct(data.original.drawdown),data.original.exits],
          ["增加退出条件",pct(data.gain),pct(data.drawdown),Math.floor(data.trades.length/2)]
        ])+'<p>遇到无量或个股一字线时，入场跳过，退出顺延重试。'+(data.pendingExit?"期末仍有未成交的退出信号。":"")+'</p>':"")+
        table(
          "信号日期|模拟成交日|模拟动作|触发原因|开盘价或指数点位",
          data.trades.map((r,i) => [...r.slice(0, 3).map(esc),esc(data.reasons[i]), num(r[3], 3)]),
        ) +
        (data.disclosures.length
          ? "<h4>" +
            esc(labData.orgs[c.org]) +
            " · 定期披露核对</h4>" +
            table(
              "报告期末|实际公告日|占总股本 %|最早模拟日|对应条件",
              data.disclosures.map(([end, notice, ratio, day]) => [
                esc(end),
                esc(notice),
                num(ratio, 3),
                esc(day),
                ratio <= +c.exit
                  ? "达到退出比例"
                  : ratio >= +c.m0
                    ? "达到进入比例"
                    : "在两阈值之间",
              ]),
            )
          : "");
    }
    if (task === "labReplay") drawStudy(data, c);
    out.scrollIntoView({ block: "start" });
  }
  function renderChoices(el,items){
    el.innerHTML=items.map(([code,title])=>'<button type="button" title="'+esc(code)+'">'+esc(title)+'</button>').join("")||"<small>暂无匹配</small>";
    el.querySelectorAll("button").forEach((b,i)=>b.onclick=()=>{
      const key=items[i][0];
      $("#lab-instrument").value=labData.indices[key]?key:"";
      $("#lab-code").value=key;
      $("#lab-code").parentElement.hidden=!!$("#lab-instrument").value;
      $("#lab-code").dispatchEvent(new Event("input",{bubbles:true}));
      root.querySelectorAll("#v5-choose button").forEach(t=>t.classList.toggle("active",t===b))
    })
  }
  function editLab(cfg) {
    const k = cfg.kind,
      t = labData.templates[k],
      technical = ["ma", "macd"].includes(k),
      back = technical || k === "holder";
    const field = (name, title, v, type = "number") =>
      "<label>" +
      esc(title) +
      '<input type="' +
      type +
      '" step="any" maxlength="30" id="lab-' +
      name +
      '" value="' +
      esc(Object.hasOwn(cfg, name) ? (cfg[name] ?? "") : (v ?? "")) +
      '"></label>';
    const box = $("#lab-form");
    root
      .querySelectorAll('[data-do="recipe"]')
      .forEach((b) => b.classList.toggle("active", b.dataset.key === k));
    box.dataset.kind = k;
    box.innerHTML =
      field("name", "策略名称", t[0], "text") +
      "<p>" +
      esc(t[6]) +
      "</p>" +
      (k === "holder"
        ? sel(
            "lab-org",
            labData.orgs.map((n, i) => [i, n]),
            cfg.org || 0,
          )
        : "") +
      (!technical && !["etf", "value"].includes(k)
        ? sel(
            "lab-scope",
            [
              ["all", "全部样本"],
              ["watch", "仅我的关注"],
            ],
            cfg.scope,
          )
        : "") +
      (technical
        ? field("fast", "快线", k === "ma" ? 5 : 12) +
          field("slow", "慢线", k === "ma" ? 20 : 26)+(k==="macd"?field("signal","信号线周期",9):'<div class="line">'+["5/10","5/20","10/30","20/60"].map(p=>'<button type="button" data-ma="'+p+'">'+p+'</button>').join("")+'</div>')
        : "") +
      "<details " +
      (["holder","leader"].includes(k) ? "open" : "") +
      "><summary>自定义门槛与权重</summary><small>默认值只作示例。权重自动归一化。缺失数值不参与有权重或有门槛的指标。</small>" +
      t
        .slice(1, 4)
        .map(
          (v, i) =>
            '<div class="line">' +
            field(
              "m" + i,
              v +
                ((k === "leader" && i === 2) || (k === "value" && i === 0)
                  ? ""
                  : " 下限"),
              t[5][i],
            ) +
            field("w" + i, "权重", t[4][i]) +
            "</div>",
        )
        .join("") +
      (k === "quality" || k === "leader"
        ? field("sector", "行业或名称关键词", "", "text")
        : "") +
      "</details>" +
      (k === "holder" ? field("exit", "退出比例 ≤ (%)", 0.5) : "") +
      '<div class="line">' +
      btn("运行筛选", "labScan", "", "active") +
      btn("保存策略", "labSave") +
      "</div>" +
      (back
        ? '<div class="study-range"><div class="line">完整年度　' +
          [3, 5, 10, 20]
            .map((y) => btn(y + " 年", "years", String(y)))
            .join("") +
          btn("清空日期", "years", "") +
          '</div><div class="line">' +
          field("begin", "开始日期", "", "date") +
          field("finish", "结束日期", "", "date") +
          "<label>大盘对照" +
          sel(
            "lab-market",
            Object.entries(labData.indices),
            cfg.market || "000300.SH",
          ) +
          "</label></div><small>留空按最近交易日数回放。自选日期使用腾讯历史数据，首载可能较慢。完整区间至少 20 个交易日。</small></div>"
        : "") +
      '<div class="line lab-modes">' +
      (technical ? btn("组合回测", "mode", "basket") : "") +
      (back
        ? btn(technical ? "个股 / 指数回测 · 短线退出" : "单股回测", "mode", "single")
        : "") +
      btn("跟踪变化", "mode", "manage") +
      "</div>" +
      '<details name="lab-mode" id="lab-manage"><summary>跟踪名单与管理策略</summary>' +
      sel(
        "lab-track",
        [
          ["off", "手动记录"],
          ["on", "运行期间自动跟踪"],
        ],
        cfg.track === true || cfg.track === "on" ? "on" : "off",
      ) +
      "<p>先保存本版参数。同一天只保留最近一次，跨日显示排名变化。关闭应用后自动跟踪停止。</p>" +
      btn("记录现在", "labCapture") +
      btn("查看变化", "labHistory") +
      btn("删除策略", "labDelete") +
      "</details>" +
      '<details name="lab-mode" id="lab-settings"><summary>实验设置 · 名单长度与回测成本</summary>' +
      field("top", "观察前几名（1–30）", 5) +
      (back
        ? field("days", "回放交易日", 180) +
          field("cost", "单边成本 / 基点", 10)
        : "") +
      "</details>" +
      (technical
        ? '<details name="lab-mode" id="lab-basket"><summary>自选股组合对比</summary><p>按关注名单，最多选前 <span id="lab-n"></span> 只。先关注至少两家公司。</p>' +
          field("step", "每隔几个交易日调仓", 5) +
          btn("比较两种策略", "labPortfolio") +
          "</details>"
        : "") +
      (back
        ? '<details name="lab-mode" id="lab-single"><summary>历史回放</summary><p>' +
          (technical
            ? "金叉时模拟买入，死叉时模拟卖出。入场还要满足上面的门槛。"
            : "已披露比例达到下限时进入，降至退出比例或以下时退出。") +
          "</p>" +
          (technical
            ? '<div id="v5-choose"><b>常用指数 · 研究代理</b><div class="line" id="v5-index"></div><details><summary>ETF、个股与我的自选</summary><div class="line" id="v5-etfs"></div><div class="line" id="v5-watch"></div><input aria-label="查找个股" id="lab-lookup" maxlength="30" placeholder="简称 / 代码 / 拼音首字母"><button type="button" id="v5-find">查找</button><div class="line" id="v5-found"></div></details></div><div class="line">'+["近1个月","近3个月","近半年","近1年"].map((p,i)=>'<button type="button" data-period="'+[21,63,120,242][i]+'">'+p+'</button>').join("")+'</div><label>回测标的' +
              sel(
                "lab-instrument",
                [["", "个股 · 输入代码"], ...Object.entries(labData.indices)],
                cfg.instrument || "",
              ) +
              "</label>"
            : "") +
          field("code", "代码", k === "holder" ? "601398" : "600519", "text") +
          field("capital","模拟本金（元）",100000)+'<details><summary>高级 · 回放成本与仓位</summary><small>仅单标的和独立批量。1 基点 = 0.01%，税率自设，默认不征收。滑点作为额外成本扣除。</small><div class="line">'+field("position","投入比例 %",100)+field("tax","卖出税率（基点）",0)+field("slip","单边滑点（基点）",0)+'</div></details>'+
          (technical?'<h4>短线退出规则 · 独立回放</h4><small>填 0 表示关闭。以买入开盘价为基准，收盘后检查，次日开盘尝试退出。跳空可能使实际亏损超过设定值。仅影响单标的，不参与组合排名。</small><div class="line">'+
            field("holdDays","持有交易日上限",0)+field("lossPct","止损跌幅 %",0)+field("profitPct","止盈涨幅 %",0)+
            '</div><div class="line"><button type="button" id="short-example">试填 5 日示例</button><button type="button" id="short-clear">仅用交叉退出</button></div>':"")+
          btn("开始回放", "labReplay") +
          (technical?'<button type="button" id="v5-multi">同一标的比策略</button><h4>批量回测 · 逐个比较</h4><button type="button" id="v5-add">将上方标的加入证券池</button><button type="button" id="v5-clear">清空证券池</button><small>共用上方规则与时间，不分配组合资金。可混填最多 8 个带后缀代码。板块只提供近期行情，建议选择最近 90 个交易日。</small><div class="line" id="batch-presets"><button type="button">光通信</button><button type="button">创业板与科创板 ETF</button><button type="button">行业板块 · 近 90 日</button></div><input aria-label="批量标的" id="lab-codes" maxlength="160" value="300308.SZ,300502.SZ,300394.SZ">'+btn("批量回测","labBatch","","active"):"") +
          "</details>"
        : "<small>此模板仅供截面筛选，未提供可复原当时全市场信息的回测数据。</small>");
    $("#lab-results").innerHTML = "";
    if(technical){
      $("#lab-single").open=true;
      const choices=$("#v5-index");
      renderChoices(choices,Object.entries(labData.indices));
      renderChoices($("#v5-etfs"),Object.entries(labData.etfs||{}));
      renderChoices($("#v5-watch"),watch.map(x=>[x,x]));
      if(cfg.codes)$("#lab-codes").value=cfg.codes;
      $("#lab-lookup").value="";
      $("#v5-find").onclick=()=>{if($("#lab-lookup").value.trim()&&!pending.id)bridge("labLookup",{q:$("#lab-lookup").value.trim()})};
      $("#v5-multi").onclick=()=>labAction("labMulti","");
      $("#v5-clear").onclick=()=>$("#lab-codes").value="";
      $("#v5-add").onclick=()=>{
        let key=$("#lab-instrument").value||$("#lab-code").value.trim().toUpperCase();
        if(/^\d{6}$/.test(key))key+=/^[03]/.test(key)?".SZ":/^[56]/.test(key)?".SH":".BJ";
        $("#lab-codes").value=[...new Set(($("#lab-codes").value+","+key).split(/[,，\s]+/).filter(Boolean))].join(",")
      };
      root.querySelectorAll("[data-period]").forEach(b=>b.onclick=()=>{
        $("#lab-begin").value=$("#lab-finish").value="";$("#lab-days").value=b.dataset.period;toggleFields();
      });
      root.querySelectorAll("[data-ma]").forEach(b=>b.onclick=()=>{
        [$("#lab-fast").value,$("#lab-slow").value]=b.dataset.ma.split("/");$("#lab-fast").dispatchEvent(new Event("input",{bubbles:true}))
      })
    }
    function toggleFields() {
      if (technical)
        $("#lab-code").parentElement.hidden = !!$("#lab-instrument").value;
      if (back)
        $("#lab-days").disabled = !!(
          $("#lab-begin").value || $("#lab-finish").value
        );
    }
    toggleFields();
    if (technical) $("#lab-n").textContent = $("#lab-top").value;
    if(technical){
      const preset=values=>{
        ["holdDays","lossPct","profitPct"].forEach((k,i)=>$("#lab-"+k).value=values[i]);
        $("#lab-holdDays").dispatchEvent(new Event("input",{bubbles:true}));
      };
      $("#batch-presets").querySelectorAll("button").forEach((b,i)=>b.onclick=()=>{
        $("#lab-codes").value=["300308.SZ,300502.SZ,300394.SZ","159915.SZ,588000.SH","881121.TI,881272.TI"][i];
        if(i===2){$("#lab-begin").value=$("#lab-finish").value="";$("#lab-days").value=90}
        $("#lab-codes").dispatchEvent(new Event("input",{bubbles:true}));
      });
      $("#short-example").onclick=()=>preset([5,3,6]);
      $("#short-clear").onclick=()=>preset([0,0,0]);
    }
    let explainLeader=()=>{};
    if(k==="leader"){
      const quick=document.createElement("div");
      quick.innerHTML='<div class="line"><button type="button">含首板</button><button type="button">二板及以上</button><button type="button">三板起 · 少炸板</button></div><p></p><small>封单占比 = 封板资金 ÷ 当日成交额。炸板指涨停后打开。修改只影响草稿，运行后查看结果，另存请先改名。</small>';
      box.querySelector("details").before(quick);
      explainLeader=()=>{
        const [boards,ratio,breaks]=[0,1,2].map(i=>$("#lab-m"+i).value);
        const weights=[0,1,2].map(i=>Number($("#lab-w"+i).value));
        const total=weights.reduce((s,w)=>s+w,0);
        quick.querySelector("p").textContent="至少 "+boards+" 板，封单占比 ≥ "+ratio+"%，最多炸板 "+breaks+" 次。"+(total>0?"三项排序权重依次为 "+weights.map(w=>num(w*100/total,1)+"%").join(" / ")+"。":"请保留至少一项权重。");
      };
      quick.querySelectorAll("button").forEach((b,i)=>b.onclick=()=>{
        const draft=[[1,0,3],[2,0,3],[3,0,1]][i];
        draft.forEach((v,j)=>$("#lab-m"+j).value=v);
        $("#lab-m0").dispatchEvent(new Event("input",{bubbles:true}));
      });
      explainLeader();
    }
    function preview(){
      const v=name=>$("#lab-"+name)?.value;
      const steps=technical?[
        (k==="ma"?"均线":"MACD")+" 快 "+v("fast")+" / 慢 "+v("slow")+"，金叉并满足门槛时进入",
        "死叉退出"+(+v("holdDays")?"，最多持有 "+v("holdDays")+" 个交易日":"")+(+v("lossPct")?"，止损 "+v("lossPct")+"%":"")+(+v("profitPct")?"，止盈 "+v("profitPct")+"%":""),
        "收盘判断，下一交易日开盘尝试成交。单边成本 "+v("cost")+" 基点。"
      ]:k==="leader"?["至少 "+v("m0")+" 连板，最多炸板 "+v("m2")+" 次","封单占比至少 "+v("m1")+"%，只做筛选与跟踪"]:k==="holder"?["披露比例达到 "+v("m0")+"% 时进入，降至 "+v("exit")+"% 时退出","只用已披露记录，不能推断每日买卖。"]:[t[6],"修改门槛和权重后，点击运行筛选。"];
      $("#rule-preview").innerHTML="<b>"+esc(t[0])+" · 规则预览</b>"+steps.map((s,i)=>"<p>"+(i+1)+". "+esc(s)+"</p>").join("");
    }
    preview();
    box.oninput = () => {
      preview();
      toggleFields();
      explainLeader();
      if (technical) $("#lab-n").textContent = $("#lab-top").value;
      $("#lab-results").innerHTML = "";
    };
  }
  function parseLab() {
    const text = $("#lab-sentence")
      .value.replace(/[\s，,。]/g, "")
      .replaceAll("％", "%");
    let cfg;
    const holder =
      /^(中央汇金|汇金资产|证金公司)持仓(?:达到|不低于)(\d+(?:\.\d+)?)%(?:进入|买入)(?:降至|低至)(\d+(?:\.\d+)?)%(?:退出|卖出)$/.exec(
        text,
      );
    const ma =
      /^(\d+)日(?:均线)?上穿(\d+)日(?:均线)?(?:进入|买入)下穿(?:退出|卖出)$/.exec(
        text,
      );
    const shortRule=/^(MACD|双均线)金叉(?:买入|进入)死叉(?:卖出|退出)最多持有(\d+)(?:个交易日|天|日)止损(\d+(?:\.\d+)?)%止盈(\d+(?:\.\d+)?)%$/i.exec(text);
    const leader = /^至少(\d+)连板炸板不超过(\d+)次$/.exec(text);
    if (holder)
      cfg = {
        kind: "holder",
        org: ["中央汇金", "汇金资产", "证金公司"].indexOf(holder[1]),
        m0: holder[2],
        exit: holder[3],
      };
    else if (shortRule) cfg={kind:shortRule[1].toUpperCase()==="MACD"?"macd":"ma",holdDays:shortRule[2],lossPct:shortRule[3],profitPct:shortRule[4]};
    else if (ma) cfg = { kind: "ma", fast: ma[1], slow: ma[2] };
    else if (leader) cfg = { kind: "leader", m0: leader[1], m2: leader[2] };
    else if (/^MACD金叉(?:进入|买入)死叉(?:退出|卖出)$/i.test(text))
      cfg = { kind: "macd" };
    if (!cfg) {
      $("#draft-status").textContent = note.textContent =
        "未识别完整条件，原策略未改动。请按示例填写或直接修改参数。";
      return;
    }
    editLab(cfg);
    if($("#lab-single"))$("#lab-single").open=true;
    $("#draft-status").textContent="已填入「"+labData.templates[cfg.kind][0]+"」，可继续修改参数。";
    $("#lab-form details").open = true;
    note.textContent = "已填入草稿，未指定的参数沿用模板。请核对规则再运行。";
  }
  function labAction(action, key) {
    if (pending.id) return;
    if (action === "labExplain") return ask(key);
    if (action === "labDraft") {
      const sentence = $("#lab-sentence").value.trim();
      if (!sentence) {
        $("#draft-status").textContent=note.textContent = "请先写下策略条件";
        return;
      }
      $("#draft-status").textContent="正在请求默认模型，请稍候…";return bridge(action, { sentence });
    }
    if (action === "years") {
      const year = Number(
        new Date().toLocaleString("en-US", {
          year: "numeric",
          timeZone: "Asia/Shanghai",
        }),
      );
      $("#lab-begin").value = key ? String(year - Number(key)) + "-01-01" : "";
      $("#lab-finish").value = key ? String(year - 1) + "-12-31" : "";
      $("#lab-begin").dispatchEvent(new Event("input", { bubbles: true }));
      return;
    }
    if (action === "mode") {
      const target = document.getElementById("lab-" + key);
      if (target) {
        target.open = true;
        target.scrollIntoView({ block: "nearest" });
      }
      return;
    }
    if (action === "parseLab") return parseLab();
    if (action === "recipe") return editLab({ kind: key });
    if (action === "restore") return editLab(labData.saved[+key]);
    const box = $("#lab-form");
    if (action === "replayPick") {
      if ($("#lab-instrument")) $("#lab-instrument").value = "";
      $("#lab-code").value = key;
      $("#lab-code").parentElement.hidden = false;
      action = "labReplay";
    }
    labConfig = { kind: box.dataset.kind };
    box.querySelectorAll("input,select").forEach((el) => {
      labConfig[el.id.slice(4)] = el.value.trim();
    });
    if (
      action === "labDelete" &&
      !confirm("删除本账号的策略「" + labConfig.name + "」？")
    )
      return;
    if (
      action === "labSave" &&
      labData.saved.some((s) => s.name === labConfig.name) &&
      !confirm("覆盖同名策略？")
    )
      return;
    $("#lab-results").innerHTML = "";
    if (
      ["labPortfolio", "labReplay", "labCapture", "labHistory"].includes(action)
    )
      box
        .querySelectorAll("details[name=lab-mode]")
        .forEach((el) => (el.open = false));
    if(["labReplay","labBatch","labMulti"].includes(action)){
      try{sessionStorage.setItem("ko-lab-last",JSON.stringify(labConfig))}catch{}
      if(action==="labMulti"){
        action="labBatch";
        let key=labConfig.instrument||labConfig.code;
        if(/^\d{6}$/.test(key))key+=/^[03]/.test(key)?".SZ":/^[56]/.test(key)?".SH":".BJ";
        labConfig.multi="1";labConfig.codes=key;$("#lab-codes").value=key
      }
    }
    bridge(action, labConfig);
  }
  let thsEnabled=false;
  const boardNav=()=>'<div class="line">'+[["industry","行业"],["concept","概念"],...(thsEnabled?[["limits","涨停池"],["ladder","连板天梯"],["billboard","龙虎榜"],["calendar","交易日历"]]:[])].map(([k,n])=>btn(n,k,"",page===k?"active":"")).join("")+'</div>';
  function ladderView(el,d) {
    const rows=d.rows, dates=d.dates;
    const up="#dc3545",down="#0a9172";
    const tint=(o,c)=>c>o?up:c<o?down:"#8897aa";
    const quote=c=>d.quotes[c]||[];
    const delta=b=>b.length>1?(b.at(-1)[2]/b.at(-2)[2]-1)*100:null;
    const gain=b=>'<strong class="'+color(delta(b))+'">'+pct(delta(b))+'</strong>';
    let selected=0,span=60;
    const counts=new Map();
    for(const r of rows)counts.set(r[2],(counts.get(r[2])||0)+1);
    function candles(b,mini){
      const n=mini?12:span, data=b.slice(-n),size=data.length;
      if(!size)return '<span>—</span>';
      const w=mini?88:560, left=mini?0:52,right=mini?w:546,top=mini?1:16,bottom=mini?33:230;
      const step=(right-left)/size;
      const x=i=>left+(i+.5)*step;
      const maxV=Math.max(1,...data.map(r=>r[5]));
      const hi=Math.max(...data.map(r=>r[3])),lo=Math.min(...data.map(r=>r[4]));
      const y=v=>top+(bottom-top)*(hi===lo ? 0.5 :(hi-v)/(hi-lo));
      const width=Math.min(step*.66,mini?5:16);
      let svg='<svg viewBox="0 0 '+w+' '+(mini?34:336)+'" role="img" aria-label="'+(mini?'近期日 K':'不复权日 K 与成交量')+'">';
      if(!mini){
        for(let i=0;i<=4;i++){
          const level=lo+(hi-lo)*i/4;
          svg+='<path d="M52 '+y(level)+'H546" stroke="currentColor" opacity=".11"/><text x="45" y="'+(y(level)+4)+'" text-anchor="end">'+num(level)+'</text>';
        }
        svg+='<path d="M52 247H546 M52 310H546" stroke="currentColor" opacity=".14"/><text x="45" y="266" text-anchor="end">成交量</text>';
      }
      data.forEach(([day,o,c,h,l,v],i)=>{
        const color=tint(o===c?(b[b.length-size+i-1]?.[2]??o):o,c),x0=x(i)-width/2;
        svg+='<path d="M'+x(i)+' '+y(h)+'V'+y(l)+'" stroke="'+color+'"/><rect x="'+x0+'" y="'+Math.min(y(o),y(c))+'" width="'+width+'" height="'+Math.max(1.3,Math.abs(y(o)-y(c)))+'" fill="'+color+'"/>';
        if(!mini){
          const height=v/maxV*54;
          svg+='<rect x="'+x0+'" y="'+(310-height)+'" width="'+width+'" height="'+height+'" fill="'+color+'" opacity=".8"/>';
        }
      });
      if(!mini){
        svg+='<defs><clipPath id="lad-price-area" clipPathUnits="userSpaceOnUse"><rect x="51" y="14" width="497" height="218"/></clipPath></defs>';
        for(const [n,col] of [[5,"#d79520"],[10,"#6672d7"]]){
          const points=[];
          data.forEach((r,i)=>{
            const end=b.length-size+i+1;
            if(end>=n)points.push(x(i)+","+y(b.slice(end-n,end).reduce((a,s)=>a+s[2],0)/n));
          });
          svg+='<polyline points="'+points.join(" ")+'" fill="none" stroke="'+col+'" stroke-width="1.6" clip-path="url(#lad-price-area)"/>';
        }
        svg+='<text x="52" y="332">'+data[0][0]+'</text><text x="546" y="332" text-anchor="end">'+data.at(-1)[0]+'</text><path id="lad-cross" stroke="currentColor" opacity=".45" stroke-dasharray="3 3"/>';
      }
      return svg+'</svg>';
    }
    el.innerHTML='<div class="lad-title"><h3>连板天梯 <small>'+rows.length+' 只</small></h3>'+sel("ths-day",dates,d.asof)+
      [...counts].map(([board,count])=>'<span>'+board+' 板 · '+count+' 只</span>').join("")+'</div>'+
      '<div class="lad-grid"><div class="lad-left"><div class="lad-row lad-head"><span>连板</span><span>股票</span><span>价格</span><span>涨幅</span><span>近 12 日 K</span></div><div id="lad-list">'+
      rows.map(([code,name,height],i)=>{
        const b=quote(code);
        return '<button type="button" class="lad-row" data-rank="'+i+'"><span><b>'+height+' 板</b></span><span>'+esc(name)+'<small>'+esc(code.slice(0,6))+'</small></span><span>'+num(b.at(-1)?.[2])+'</span>'+gain(b)+'<span>'+candles(b,true)+'</span></button>';
      }).join("")+'</div></div><div id="lad-focus"></div></div>'+
      '<small>按连板数排序，点击股票切换大图。涨幅按不复权日线与上一根收盘价计算，除权日可能与交易所涨幅不同。天梯与涨停池统计范围可能不同。</small>';
    $("#ths-day").onchange=e=>{
      const day=e.target.value;
      $("#lad-focus").textContent="正在加载 "+day+" 行情…";
      $("#lad-list").innerHTML="";
      bridge("ladder",{day});
    };
    function focusRow(i){
      selected=i;
      for(const elem of el.querySelectorAll("[data-rank]"))elem.setAttribute("aria-pressed",String(+elem.dataset.rank===i));
      const [code,name,height]=rows[i],b=quote(code),box=$("#lad-focus");
      box.innerHTML='<div class="lad-title"><h3>'+esc(name)+'</h3><small>'+esc(code)+'</small><b>'+num(b.at(-1)?.[2])+'</b>'+gain(b)+btn("个股详情 →","detail",code,"link")+'</div>';
      if(!b.length){box.insertAdjacentHTML("beforeend","<p>该日暂无可核验的价格与日线。</p>");return}
      box.insertAdjacentHTML("beforeend",'<div class="lad-title"><small>不复权日 K　<span style="color:#d79520">MA5</span>　<span style="color:#6672d7">MA10</span></small>'+[20,60].map(n=>'<button type="button" data-span="'+n+'" aria-pressed="'+(n===span)+'">'+n+' 日</button>').join("")+'</div><div id="lad-values"></div>'+candles(b,false));
      for(const button of box.querySelectorAll("[data-span]"))button.onclick=()=>{span=+button.dataset.span;focusRow(selected)};
      const svg=box.querySelector("svg"),data=b.slice(-span);
      function point(j){
        const [day,o,c,h,l,v]=data[j];
        $("#lad-values").textContent=day+"　开 "+num(o)+"　高 "+num(h)+"　低 "+num(l)+"　收 "+num(c)+"　量 "+num(v/10000)+" 万股";
        $("#lad-cross").setAttribute("d","M"+(52+494*(j+.5)/data.length)+" 16V310");
      }
      inspectGraph(svg,data.length,x=>Math.floor((x-52)*data.length/494),(j,pin)=>{
        point(j);
        const [day,o,c,h,l,v]=data[j],top=Math.max(...data.map(r=>r[3])),bottom=Math.min(...data.map(r=>r[4]));
        pointHint(svg,52+494*(j+.5)/data.length,16+214*(top-c)/(top-bottom||1),
          [day,"开 "+num(o)+"　收 "+num(c),"高 "+num(h)+"　低 "+num(l),"成交量 "+num(v/10000)+" 万股"],pin);
      },()=>point(data.length-1));
      point(data.length-1);
    }
    for(const element of el.querySelectorAll("[data-rank]"))element.onclick=()=>focusRow(+element.dataset.rank);
    if(rows.length)focusRow(0);else $("#lad-focus").textContent="当日暂无连板记录";
  }
  function cashLabel(v) {
    if (v == null) return "—";
    if (Math.abs(v)>=1e8) return num(v/1e8)+" 亿元";
    if (Math.abs(v)>=1e4) return num(v/1e4)+" 万元";
    return num(v)+" 元";
  }
  function minuteLine(q, large=false) {
    const data=q.points, prev=q.prev, values=data.map(r=>r[1]);
    const width=large?720:148, h=large?130:38;
    const span=Math.max(...values.map(v=>Math.abs(v-prev)),prev*.0001);
    const y=v=>(h/2-(v-prev)/span*(h/2-2)).toFixed(2);
    const x=t=>((Number(t.slice(0,2))*60+Number(t.slice(2))-570-(t>="1300"?90:0))*width/240).toFixed(2);
    const path=data.map(([t,v],i)=>(i?"L":"M")+x(t)+" "+y(v)).join("");
    const last=data.at(-1), label=q.day+" "+last[0].slice(0,2)+":"+last[0].slice(2);
    const ink=q.change>0?"#cf3344":q.change<0?"#078763":"#65758c";
    const desc=esc(q.source)+" · "+label+"　昨收 "+num(prev)+"　高 "+num(Math.max(...values))+"　低 "+num(Math.min(...values));
    return '<div style="min-width:125px" title="'+esc(desc)+'"><svg role="img" aria-label="'+esc(desc)+'" viewBox="0 0 '+width+' '+h+'" preserveAspectRatio="none" style="width:'+(large?"100%":"148px")+'!important;height:'+h+'px!important;display:block"><path stroke="#9daaba" stroke-dasharray="3 3" d="M0 '+h/2+'H'+width+'"/><path d="'+path+'" fill="none" stroke="'+ink+'" stroke-width="1.6" vector-effect="non-scaling-stroke"/><circle fill="'+ink+'" cx="'+x(last[0])+'" cy="'+y(last[1])+'" r="2"/></svg><small>'+esc(large?"09:30　—　11:30 / 13:00　—　15:00　 ·　"+desc:label)+'</small></div>';
  }
  function paintMinutes(data) {
    main.querySelectorAll("[data-minute]").forEach(el=>{
      const q=data[el.dataset.minute], kind=el.dataset.kind;
      if (!q) {
        if(kind==="line") el.textContent=el.dataset.minute.endsWith(".TI")?"板块分时暂不可用":"该日暂无分时";
        if(kind==="index") el.textContent="暂无板块分时";
        return;
      }
      const price=num(q.points.at(-1)[1]), gain='<strong class="'+color(q.change)+'">'+pct(q.change)+'</strong>';
      if (kind==="index") el.innerHTML='<div class="line"><b>'+price+' 点</b>'+gain+'</div>'+minuteLine(q,true);
      if (kind==="gain") el.innerHTML=gain;
      if (kind==="price") el.textContent=price;
      if (kind==="line") el.innerHTML=minuteLine(q);
      if (kind==="index"||kind==="line"){
        const svg=el.querySelector("svg"),large=kind==="index";
        const elapsed=t=>Number(t.slice(0,2))*60+Number(t.slice(2))-570-(t>="1300"?90:0);
        const width=large?720:148,height=large?130:38;
        const scale=Math.max(...q.points.map(r=>Math.abs(r[1]-q.prev)),q.prev*.0001);
        inspectGraph(svg,q.points.length,x=>{
          const t=x*240/width;
          return q.points.reduce((best,r,i)=>Math.abs(elapsed(r[0])-t)<Math.abs(elapsed(q.points[best][0])-t)?i:best,0);
        },(i,pin)=>{
          const [t,v]=q.points[i], label=t.slice(0,2)+":"+t.slice(2);
          const lines=[label+"　"+num(v),pct((v/q.prev-1)*100)+" · "+q.source];
          pointHint(svg,elapsed(t)*width/240,height/2-(v-q.prev)/scale*(height/2-2),lines,pin);
        });
      }
    });
  }
  function quoteList(el,task,d) {
    const rows=d.rows||[], bill=task==="billboard", members=task==="members", board=!bill&&!members;
    const heading=bill?"龙虎榜 · "+rows.length+" 条记录":members?esc(d.title)+" · "+rows.length+" 家成分股":"板块热度 · "+rows.length+" / "+d.total+" 个指数";
    const range=bill?sel("ths-range",[["all","全部区间"],...[...new Set(rows.map(r=>r[2]).filter(n=>Number.isInteger(n)&&n>0))].sort((a,b)=>a-b).map(n=>[String(n),n+" 日榜"])],"all"):"";
    const hint=bill?"金额为上榜区间合计，净买入 = 买入 − 卖出。分时和涨跌幅仅看榜单末日，不同区间不要相加。":members?"按分时最新价对昨收计算涨跌，点公司看业绩。":"快照按涨幅排序。休市时展示最近交易日分时，日期见图下。点板块查看成分股。";
    const cell=(code,kind,fallback="—")=>'<div data-minute="'+esc(code)+'" data-kind="'+kind+'">'+fallback+'</div>';
    el.innerHTML='<div class="line"><h3>'+heading+'</h3>'+(members?btn("返回板块",d.kind):"")+'</div>'+
      (members?cell(d.code,"index","正在读取板块走势…"):"")+'<p>'+hint+' 虚线为昨收，时间以图下标注为准。</p>'+
      '<div class="line">'+range+'<input id="'+(bill?"ths-stock":"ths-find")+'" placeholder="按名称或代码筛选" aria-label="按名称或代码筛选"><div id="minute-pages" class="line"></div></div><div id="'+(bill?"ths-bill":"ths-board")+'"></div>';
    let pageIndex=0, timer;
    const search=$(bill?"#ths-stock":"#ths-find");
    function draw(){
      clearTimeout(timer);
      const days=$("#ths-range")?.value||"all", term=search.value.trim().toUpperCase();
      const list=rows.filter(r=>(days==="all"||String(r[2])===days)&&(r[0]+r[1]).toUpperCase().includes(term));
      const pages=Math.max(1,Math.ceil(list.length/10));
      pageIndex=Math.max(0,Math.min(pageIndex,pages-1));
      const visible=list.slice(pageIndex*10,pageIndex*10+10);
      const nav=$("#minute-pages");
      nav.innerHTML='<button type="button" '+(!pageIndex?"disabled":"")+'>上一页</button><span>'+(pageIndex+1)+' / '+pages+'　共 '+list.length+' 条</span><button type="button" '+(pageIndex+1>=pages?"disabled":"")+'>下一页</button>';
      nav.firstChild.onclick=()=>{pageIndex--;draw()};
      nav.lastChild.onclick=()=>{pageIndex++;draw()};
      const header=board?"板块|快照涨跌|最近分时 · 交易日期|成交额":bill?"公司|当日涨跌|上榜日分时|区间|买入金额|卖出金额|净买入|机构净买入":"公司|最新价（元）|涨跌幅|分时走势";
      $(bill?"#ths-bill":"#ths-board").innerHTML=table(header,visible.map(r=>{
        const c=r[0], trend=cell(c,"line","读取中…");
        if(board) return [btn(r[1],"members",c,"link"),'<b class="'+color(r[2])+'">'+pct(r[2])+'</b>',trend,cashLabel(r[3])];
        const name=link(c,r[1]),gain=cell(c,"gain");
        if(!bill) return [name,cell(c,"price"),gain,trend];
        return [name,gain,trend,r[2]?esc(r[2])+" 日":"—",...r.slice(3).map((v,i)=>'<span class="'+(i>=2?color(v):"")+'">'+(i>=2&&v>0?"+":"")+cashLabel(v)+'</span>')];
      }));
      const codes=[...new Set([members&&d.code,...visible.map(r=>r[0])].filter(Boolean))].join(",");
      if(codes) timer=setTimeout(()=>{
        if(el.isConnected && !main.hidden && nav.isConnected) bridge("minuteRows",{codes,day:bill?d.asof.slice(0,10):""});
      },180);
    }
    search.oninput=()=>{pageIndex=0;draw()};
    if(bill) $("#ths-range").onchange=search.oninput;
    draw();
  }
  function showResearch(task,d){
    const money=v=>v==null?"—":Math.abs(v)>0&&Math.abs(v)<500000?num(v/1e8,5):num(v/1e8);
    const safe=v=>v==null?"—":esc(String(v));
    const stock=r=>link(r[0],r[1]);
    if(task==="statements"){
      const heads=["营业收入|营业利润|净利润|归母净利润","总资产|总负债|股东权益|货币资金","经营净额|投资净额|筹资净额|现金及等价物净增加"];
      $("#panel").innerHTML='<p>同花顺 · 亿元 · 利润和现金流按年初至报告期末累计，资产负债取期末值。单季变化见「一分钟读业绩」。</p>'+Object.entries(d.forms).map(([name,rows],i)=>'<section><h3>'+esc(name)+'</h3>'+table("报告期末|披露日|"+heads[i],rows.map(r=>[safe(r[0]),safe(r[1]),...r.slice(2).map(money)]))+'</section>').join("");
      return;
    }
    main.innerHTML=boardNav()+'<section id="ths-research"><small>同花顺　'+safe(d.asof||"")+'</small><div id="ths-content"></div></section>';
    const el=$("#ths-content");
    const rows=d.rows||[];
    if(["industry","concept","members","billboard"].includes(task)){
      quoteList(el,task,d);
    }else if(task==="limits"){
      el.innerHTML='<h3>涨停池 · '+rows.length+' 只</h3><p>按连板数从高到低排列，同板数按涨停时间排序。题材来自行情源。</p><div class="line">'+sel("ths-level",[["all","全部"],["first","只看首板"],["many","只看连板"]],"all")+'<input id="ths-pool-find" placeholder="股票或题材" aria-label="搜索股票或题材"></div><div id="ths-pool"></div>';
      function pool(){
        const level=$("#ths-level").value,query=$("#ths-pool-find").value.trim().toLowerCase();
        const list=rows.filter(r=>(level==="all"||(level==="first"?r[2]===1:r[2]>=2))&&[r[0],r[1],r[6]].join(" ").toLowerCase().includes(query));
        $("#ths-pool").innerHTML='<small>当前 '+list.length+' 只 · — 表示缺失</small>'+table("个股|连板数|涨停时间|开板次数|封单 / 亿元|关联题材",list.map(r=>[stock(r),safe(r[2]),safe(r[3]),safe(r[4]),money(r[5]),safe(r[6])]));
      }
      $("#ths-level").onchange=pool;$("#ths-pool-find").oninput=pool;pool();
    }else if(task==="ladder"){
      ladderView(el,d);
    }else if(task==="calendar"){
      const months=[...new Set(d.days.map(x=>x.slice(0,7)))].reverse();
      el.innerHTML='<h3>近一年交易日 · '+d.days.length+' 天</h3><p>数据截至 '+safe(d.days.at(-1))+'。仅展示来源列出的交易日。</p>'+sel("ths-month",months,months[0])+'<div id="ths-days" class="line"></div>';
      const drawDays=()=>{$("#ths-days").innerHTML=d.days.filter(x=>x.startsWith($("#ths-month").value)).map(x=>'<span>'+safe(x.slice(5))+' 周'+"日一二三四五六"[new Date(x).getUTCDay()]+'</span>').join("")};
      $("#ths-month").onchange=drawDays;drawDays();
    }
  }
  function render(task, d) {
    if(task==="review"||task==="reportV5"){
      const box=$("#v5-dialog");
      if(!box)return;
      box.innerHTML='<div class="line"><button type="button" id="v5-close">返回</button><button type="button" id="v5-print">打印 / 保存 PDF</button><button type="button" id="v5-explain">让 AI 解读 · 填入问题</button></div>'+(d.report||d.html);
      const card=box.querySelector("details");if(card)card.open=true;
      $("#v5-close").onclick=()=>box.close();
      $("#v5-print").onclick=()=>window.print();
      $("#v5-explain").onclick=()=>{
        const refs=[...box.querySelectorAll("a")].map(a=>a.href);
        const evidence=card?.innerText||"";
        box.close();
        ask("请区分已披露事实、指标异常和待核实推测，逐条引用以下资料网址，禁止推断造假或 ST。不足时明确说不能确认。\n"+evidence.slice(0,2200)+"\n"+[...new Set(refs)].slice(0,10).join("\n"));
      };
      return;
    }
    if (d?.source==="同花顺" && ["industry","concept","members","limits","ladder","calendar","billboard","statements"].includes(task)) return showResearch(task,d);

    if (task.startsWith("lab")) {
      laboratory(task, d);
      return;
    }
    if (task === "star") {
      watch = d;
      $("[data-do=star]").textContent = watch.includes(code)
        ? "取消关注"
        : "＋ 关注";
      return;
    }
    if (task === "home") {
      watch = d.watch;
      ends = d.ends;
      end = d.end;
      const up = d.indices.filter((q) => q.change > 0).length;
      main.innerHTML =
        cards(d.indices) +
        `<div class="line"><strong>${d.indices.length ? "当前 " + d.indices.length + " 个指数中，" + up + " 个上涨" : "暂无报价"}</strong><small>点指数看分时与日 K</small> ${btn("全部指数 →", "indices")}</div>
     <div class="shortcuts">${btn("哪些公司业绩在增长？", "screen")}${btn("哪些板块升温了？", "industry")}${thsEnabled?btn("哪些股票连续涨停？","ladder"):""}${btn("国家队持仓变了吗？", "radar")}${btn("宽基资金流入还是流出？", "pulse")}${btn("试试策略选股", "lab")}${btn("关注公司有新公告吗？", "alerts")}</div><h3>我的关注</h3><div id="my-list">搜索公司后点「＋ 关注」，在这里查看行情。</div>`;
      const overview=document.createElement("div");
      overview.id="home-digest"; overview.textContent="正在读取板块、涨停与 ETF 资金…";
      $(".shortcuts").before(overview);
      $(".shortcuts").insertAdjacentHTML("afterend",'<details><summary>初次使用 · 研究一家公司</summary><p>公司研究切换 A 股 / 美股。搜索公司后展开 ⚠，查看财报与公告。资金与机构 → 「国家队」资金观察 → 点分类切换 ETF，机构持有与每日申赎分开看。知识库与模型中配置服务与密钥，先测试连接。策略实验室选 MACD 或双均线，选指数后开始回放。AI 起草可选，历史计算无需模型。</p></details><div id="v5-daily"></div>');
      bridge("homeDigest");
      return;
    }
    if(task==="homeDigest"){
      const slot=$("#home-digest");if(!slot)return;
      slot.innerHTML=[["industry","领涨行业"],["limits","涨停焦点"],["pulse","ETF 资金 · 沪市样本"]].map(([key,label])=>{
        const [stamp,rows]=d[key]||["暂无可核实的快照",[]];
        const act=key==="limits"&&!thsEnabled?"lab":key;
        return '<section><div class="line">'+btn(label+" ›",act,"","link")+'</div><small>'+(key==='pulse'?'净申赎估算 · ':'快照 · ')+esc(stamp)+'</small>'+
          rows.map(([c,n,v])=>{
            const name=key==="industry"&&c?btn(n,"members",c,"link"):key==="limits"?btn(n,"detail",c,"link"):btn(n,key,"","link");
            const value=key==="industry"?pct(v):key==="limits"?(v?v+" 板":"涨停"):(v>0?"净申购 +":v<0?"净赎回 ":"持平 ")+cashLabel(v*1e8);
            return '<div class="digest-item">'+name+'<b class="'+color(v)+'">'+esc(value)+'</b></div>';
          }).join("")+'</section>';
      }).join("");
      if($("#v5-daily"))$("#v5-daily").innerHTML='<details open><summary>每日研究简报 · 打开时读取 / 前 5 家关注</summary>'+(d.bulletin||[]).filter(Boolean).map(([c,a,f])=>'<p>'+link(c,c)+' '+esc(a[0]+" "+a[2])+(f?"　⚠ 核对 "+esc(f[0]+" "+f[2]):"")+'</p>').join("")+'<small>无记录时请先关注公司或稍后刷新。未开启常驻监控。</small></details>';
      if(watch.length)bridge("homeWatch");return;
    }
    if (task === "homeWatch") {
      $("#my-list").innerHTML = cards(d);
      if (d.length) bridge("alerts");
      return;
    }
    if (task === "search") {
      main.innerHTML = table(
        "证券|操作",
        d.map((r) => [link(...r), btn("查看走势", "detail", r[0])]),
      );
      return;
    }
    if (task === "indices" || task === "watch") {
      main.innerHTML =
        (task === "watch"
          ? btn("重点公告", "alerts") +
            btn("检查财务风险", "health") +
            "<p>最多 30 项。与公司研究的四家对比列表分开保存。</p>"
          : "") +
        cards(d) +
        (d.length
          ? ""
          : "<p>搜索上方的公司或指数，进入详情后点「＋ 关注」。</p>");
      return;
    }
    if (task === "chart") {
      detail(d);
      return;
    }
    if (task === "health") {
      main.innerHTML =
        "<p>最新披露的年初至今累计口径。只检查亏损、增收不增利和盈利但经营现金净流出。</p>" +
        table(
          "公司|报告期|需要核对",
          d.map((r) => [link(r[0], r[1]), esc(r[2]), esc(r[3])]),
        );
      return;
    }
    if (task === "compare") {
      main.innerHTML = "<section>" + d + "</section>";
      explain();
      return;
    }
    if (task === "tick") {
      if (page === "chart" && sub === "chart" && (chart||$("#ko-minute-view"))) {
        if($("#candles .locked")) return;
        const old = lastQuote;
        lastQuote = d.quote;
        lastQuote.barSource=d.barSource;
        if (
          old.source !== lastQuote.source || old.barSource !== d.barSource || old.stamp !== lastQuote.stamp ||
          bars.at(-1).timestamp !== d.bars.at(-1).timestamp
        ) {
          bars = d.bars;
          $("#price").textContent =
            num(lastQuote.price) + "　" + pct(lastQuote.change);
          $("#price").className = color(lastQuote.change);
          $("#quote-info").textContent = details(lastQuote);
          $("#bar-source").textContent=d.barSource||"东方财富 / 腾讯";
          if(period==="today")timeChart();
          else {chart.applyNewData(bars);readCandle(bars.at(-1))}
          $("#bar-time").textContent = new Date(
            bars.at(-1).timestamp,
          ).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai" });
        }
      }
      return;
    }
    if (task === "financial") {
      $("#panel").innerHTML = d
        .map(
          (s, i) =>
            "<section><h3>" +
            (i ? "年度" : "单季") +
            " · 收入、利润和现金流怎么样？</h3>" +
            s +
            "</section>",
        )
        .join("");
      explain();
      return;
    }
    if (task === "events" || task === "alerts") {
      const el =
        task === "events"
          ? $("#panel")
          : page === "home"
            ? document.createElement("section")
            : main;
      if (page === "home") {
        if (!d.length) return;
        main.append(el);
        d = d.slice(0, 4);
      }
      el.innerHTML =
        (page === "home"
          ? "<h3>近期关注动态</h3>"
          : "<p>标题分类仅供提示，请核对原文。每家最多显示最近 6 条重点提醒，个股页可查看 25 条公告。</p>") +
        table(
          "日期|分类|原文",
          d.map((row) => {
            const [day, kind, title, url] = row.slice(-4);
            return [
              esc(day),
              esc(kind),
              '<a target="_blank" rel="noopener noreferrer" href="' +
                esc(url) +
                '">' +
                esc(title) +
                " ↗</a>",
            ];
          }),
        );
      return;
    }
    if (task === "flow" && !Array.isArray(d)) {
      $("#panel").innerHTML =
        "<section><h3>" +
        esc(d.name) +
        " · 资金净额 " +
        (d.net == null ? "—" : num(d.net / 10000) + " 万元") +
        "</h3>新浪财经资金快照，接口未提供交易时间。抓取于 " +
        esc(d.fetched) +
        "。此数据不能识别买卖机构。</section>";
      return;
    }
    if (task === "flow") {
      $("#panel").innerHTML =
        "<p>单位为万元。主力净流入为行情商订单统计，无法据此识别机构。</p>" +
        table(
          "日期|主力|小单|中单|大单|超大单",
          d.map((r) => [
            esc(r[0]),
            ...r.slice(1).map((v) => (v == null ? "—" : num(v / 10000))),
          ]),
        );
      return;
    }
    if (task === "screen") {
      pool = d;
      main.innerHTML = `<div class="line">${periodPicker()}${searchBox()}${sel(
        "sortby",
        [
          [4, "总营收增速优先"],
          [5, "利润增速优先"],
          [6, "ROE 优先"],
          [8, "归母净利润优先"],
        ],
        8,
      )}</div>
       <details><summary>用一句话筛选 · 规则识别</summary><input id="plain" maxlength="36" placeholder="半导体营收利润双增">${btn("应用条件", "plain")}<p>行业名可省略，支持“营收利润双增”“现金流为正且盈利”“盈利但现金流为负”“高ROE”。</p></details>
       <p>年初至报告期末 · 共 ${pool.length} 条已披露记录，可能含已退市公司。同比使用数据源公布口径，缺失项不通过对应条件。</p>
       <div class="line">${["营收和利润都增长", "赚钱且现金流为正", "加权 ROE ≥ 10%", "盈利但现金净流出", "全部披露"].map((v, i) => btn(v, "rule", ["growth", "cash", "roe", "risk", "all"][i])).join("")}</div>
       <details><summary>更多条件 · 设置下限</summary><div class="line"><label>总营收同比 % <input type="number" id="min-sales"></label><label>归母同比 % <input type="number" id="min-earn"></label><label>加权 ROE % <input type="number" id="min-roe"></label></div></details>
       <div id="compare-list"></div><div id="results"></div>`;
      screen();
      return;
    }
    if (task === "industry" || task === "concept") {
      main.innerHTML =
        boardNav() +
        "<p>热度按涨跌幅排列。" +
        esc(d[0]?.[5]) +
        '</p><div class="tiles">' +
        d
          .slice(0, 12)
          .map(
            (r) =>
              '<div class="' +
              color(r[1]) +
              '">' +
              esc(r[0]) +
              "<br><b>" +
              pct(r[1]) +
              "</b></div>",
          )
          .join("") +
        "</div>" +
        (d[0]?.length === 8
          ? table(
              "板块|涨跌|成交额 / 亿元|样本数",
              d.map((r) => [
                esc(r[0]),
                pct(r[1]),
                r[6] == null ? "—" : num(r[6] / 1e8),
                esc(r[7]),
              ]),
            )
          : table(
              "板块|涨跌|主力净流入 / 亿元|上涨家数|下跌家数",
              d.map((r) => [
                esc(r[0]),
                pct(r[1]),
                r[2] == null ? "—" : num(r[2] / 1e8),
                esc(r[3]),
                esc(r[4]),
              ]),
            ));
      return;
    }
    if (task === "holders" || task === "national") {
      const el = task === "holders" ? $("#panel") : main;
      if (task === "national" && !$("#results"))
        el.innerHTML =
          financeTabs() +
          "<p>仅统计中央汇金投资、中央汇金资产管理和中国证券金融出现在十大流通股东中的公开记录。未上榜不等于清仓，变化不等于当日买卖。</p>" +
          periodPicker() +
          searchBox() +
          '<div id="results"></div>';
      const t = task === "holders" ? el : $("#results");
      t.innerHTML = read(d, (a) =>
        table(
          "公司|报告期|流通股东|持股 / 万股|流通占比|披露变化 / 股|数据更新",
          a.map((r) => [
            link(r[0], r[1]),
            esc(r[6]),
            esc(r[2]),
            r[3] == null ? "—" : num(r[3] / 1e4),
            pct(r[4]),
            esc(r[5]),
            esc(r[7]),
          ]),
        ),
      );
      return;
    }
    if(task==="radar")return showRadar(d);if(task==="etfk")return drawETF(d);
    if (task === "pulse") return showPulse(d,d.selected||!!d.wide);
    if (task === "etf") {
      if (!$("#results"))
        main.innerHTML =
          financeTabs() +
          "<p>沪市 ETF · " +
          esc(d.latest) +
          " 与 " +
          esc(d.base) +
          " 相比。单位为万份，份额变化无法确认具体买卖方。</p>" +
          searchBox() +
          '<div id="results"></div>';
      $("#results").innerHTML = read(
        d.rows.sort((a, b) => Math.abs(b[3]) - Math.abs(a[3])),
        (a) =>
          table(
            "基金|代码|总份额|份额变化",
            a.map((r) => [esc(r[1]), esc(r[0]), num(r[2]), num(r[3])]),
          ),
      );
      return;
    }
    if (task === "billboard")
      main.innerHTML =
        financeTabs() +
        "<p>近期上榜记录，同一公司可能有多个原因。金额按元、万元或亿元显示。</p>" +
        table(
          "日期|公司|上榜净额|上榜原因",
          d.map((r) => [
            esc(r[2]),
            link(r[0], r[1]),
            cashLabel(r[3]),
            esc(r[4]),
          ]),
        );
  }
  window.koDeskReply = (payload) => {
    const r = JSON.parse(payload);
    if (!pending.id || r.id !== pending.id) return;
    const task = pending.task;
    if(task==="minuteRows" || task==="stockBrief"){
      pending={};
      note.textContent=r.error||r.notes?.join("　")||"";
      if(task==="minuteRows") return paintMinutes(r.data||{});
      if($("#stock-risk"))$("#stock-risk").innerHTML=r.data?.warning||"⚠ 风险数据不足，可稍后重新核查";
      const box=$("#stock-summary");
      if(box) box.innerHTML=r.data?'<small>最新业绩 · 东方财富</small><h3>'+esc(r.data.lines[0])+'</h3>'+r.data.lines.slice(1).map(l=>'<p>'+esc(l)+'</p>').join("")+'<a href="'+esc(r.data.url)+'" target="_blank" rel="noopener">核对财务数据 ↗</a>':"暂无可核实的业绩，请稍后查看「一分钟读业绩」。";
      return;
    }
    if (
      task.startsWith("lab") &&
      task !== "lab" &&
      task !== "labDraft" && task !== "labLookup" &&
      $("#lab-form")
    ) {
      const inputs = Array.from(
        $("#lab-form").querySelectorAll("input,select"),
      );
      if (
        inputs.some((el) => labConfig[el.id.slice(4)] !== el.value.trim()) &&
        ["labReplay", "labScan"].includes(task)
      ) {
        pending = {};
        note.textContent = "条件已变更，请重新运行";
        return;
      }
    }
    pending = {};
    if(typeof r.ths==="boolean")thsEnabled=r.ths;
    note.textContent = r.error || r.notes.join("　");
    if(r.error && ["members","limits","calendar","ladder","industry","concept","billboard"].includes(task))main.innerHTML=boardNav()+"<p>未获取到数据，请切换栏目或稍后重试。</p>";
    if (r.error){if($("#v5-dialog p"))$("#v5-dialog p").textContent="数据不足，请稍后重试";if(task==="homeDigest"&&$("#home-digest")){$("#home-digest").textContent="快照不可用，请点击更新重试";if(watch.length)bridge("homeWatch")}if(task==="labDraft"&&$("#draft-status"))$("#draft-status").textContent=r.error;if(task==="etfk"&&$("#etf-candles"))$("#etf-candles").textContent="未取得可核验的日线，请稍后重试。";return;}
    if (!["star","review","reportV5"].includes(task)) lastData = r.data;
    render(task, r.data);
    if (page === "chart" && task === sub && sub !== "chart")
      $("#panel")?.scrollIntoView({ block: "nearest" });
  };
  $("form").onsubmit = (e) => {
    e.preventDefault();
    go("search", { q: $("#desk-search").value });
  };
  root.addEventListener("click", (e) => {
    const b = e.target.closest("button[data-do]");
    if (!b) return;
    const { do: action, key } = b.dataset;
    if (
      [
        "parseLab",
        "years",
        "mode",
        "labDraft",
        "labExplain",
        "labPortfolio",
        "labCapture",
        "labHistory",
        "labScan",
        "labSave",
        "labDelete",
        "labReplay",
        "labBatch",
        "recipe",
        "restore",
        "replayPick",
      ].includes(action)
    ) {
      labAction(action, key);
      return;
    }
    if (action === "plain") {
      simpleRules();
      return;
    }
    if(action==="review"||action==="reportV5"){
      if(pending.id&&!["stockBrief","tick","minuteRows","etfk"].includes(pending.task))return;
      if(pending.task==="stockBrief"){
        if($("#stock-risk"))$("#stock-risk").textContent="⚠ 请展开风险详情";
        $("#stock-summary")?.remove()
      }
      $("#v5-dialog")?.remove();
      const dialog=document.createElement("dialog");dialog.id="v5-dialog";
      dialog.innerHTML='<button type="button">关闭</button><p>正在核对公开资料…</p>';
      root.append(dialog);dialog.showModal();
      dialog.querySelector("button").onclick=()=>dialog.close();
      dialog.onclose=()=>dialog.remove();
      bridge(action,{code:key});return;
    }
    if (action === "pick") {
      if (compare.includes(key)) compare = compare.filter((c) => c !== key);
      else if (compare.length < 4) compare.push(key);
      else note.textContent = "最多对比 4 家";
      screen(true);
      return;
    }
    if (action === "compare") {
      go("compare", { codes: compare.join(",") });
      return;
    }
    if (action === "detail") {
      period = ["members","billboard"].includes(page) ? "today" : "101";
      adjust = "0";
      go("chart", { code: key });
      return;
    }
    if (action === "star") {
      if (!pending.id || ["tick","stockBrief"].includes(pending.task)) bridge("star", { code });
      return;
    }
    if(action==="period"){if(period!==key){period=key;go("chart")}return}
    if (action === "bar-ask") {
      const info = $("#selected-bar").textContent.replace(
        "问这根线",
        "",
      );
      ask(
        lastQuote.name +
          " " +
          code +
          " " +
          days.find(([v])=>v===period)[1] +
          " " +
          ($("#adjust")?.selectedOptions[0].text || "") +
          " " +
          info +
          "。请解释这根 K 线，区分可见量价和需要进一步核实的消息。",
      );
      return;
    }
    if (action === "askReport") return ask("帮我分析"+lastQuote.name+"（"+code+"）最近的财报，附原文链接。");
    if (action === "ask") {
      ask(
        lastQuote.name +
          "（" +
          code +
          "）" +
          lastQuote.stamp +
          " 的报价为 " +
          lastQuote.price +
          "，涨跌幅 " +
          pct(lastQuote.change) +
          "。请解释这些数据的含义，区分已知事实与待核实的原因。",
      );
      return;
    }
    if (action === "research") {
      document.querySelector("#research-tab-button").click();
      const radio = [...document.querySelectorAll(".ko-markets input")].find(
        (r) => r.value === "A 股",
      );
      if (radio && !radio.checked) radio.click();
      setTimeout(() => {
        const q = document.querySelector("#cn-peer-search textarea");
        if (q) {
          q.value = code.slice(0, 6);
          q.dispatchEvent(new Event("input", { bubbles: true }));
          setTimeout(()=>document.querySelector("#research-tab button.ko-find, #research-tab .ko-find button")?.click(),100);
        }
      }, 450);
      return;
    }
    if (action === "sub") {
      if(pending.task==="stockBrief") $("#stock-summary")?.remove();
      if (["tick","stockBrief"].includes(pending.task)) pending = {};
      if (pending.id) return;
      sub = key;
      $("#panel").hidden = sub === "chart";
      $("#panel").innerHTML = "";
      if (sub === "chart")
        $("#chart-panel").scrollIntoView({ block: "nearest" });
      else bridge(sub, { code });
      return;
    }
    if (action === "screen")
      category = b.closest(".shortcuts") ? "growth" : "all";
    if (action === "rule") {
      category = key;
      limit = 40;
      screen();
      return;
    }
    if (action === "more") {
      limit += 60;
      if (page === "screen") screen();
      else render(page, lastData);
      return;
    }
    if (action === "reload") {
      go(
        page,
        page === "compare"
          ? { codes: compare.join(",") }
          : page === "search"
            ? { q: $("#desk-search").value }
            : {},
      );
      return;
    }
    if (action === "expand") {
      if (document.fullscreenElement) document.exitFullscreen();
      else $("#chart-panel").requestFullscreen();
      return;
    }
    if (action === "saveparams") {
      const update = {};
      for (const input of root.querySelectorAll('[id^="par-"]')) {
        const values = input.value.split(/[,，]/).map(Number),
          name = input.id.slice(4);
        if (
          !values.length ||
          values.length > 6 ||
          values.some((n) => !Number.isInteger(n) || n < 1 || n > 250) ||
          (!["MA", "EMA"].includes(name) &&
            values.length !==
              { MACD: 3, RSI: 3, KDJ: 3, BOLL: 2, BIAS: 3, CCI: 1, OBV: 1 }[
                name
              ]) ||
          (name === "MACD" && values[0] >= values[1])
        ) {
          note.textContent =
            "请按原参数个数输入 1–250 的整数，MACD 快线须短于慢线。";
          return;
        }
        update[name] = values;
      }
      Object.assign(params, update);
      try {
        localStorage.setItem("ko-indicators", JSON.stringify(params));
      } catch {}
      note.textContent = "已更新图表参数";
      draw();
      return;
    }
    if(action==="members")return go(action,{kind:page==="home"?"industry":page,code:key});
    go(action);
  });
  root.addEventListener("input", (e) => {
    if (e.target.id === "row-filter") {
      filter = e.target.value;
      limit = 40;
      if (page === "screen") screen();
      else render(page, lastData);
    }
    if (e.target.id.startsWith("min-")) screen();
  });
  root.addEventListener("change", (e) => {
    const v = e.target.value;
    switch (e.target.id) {
      case "report-end":
        end = v;
        go(page);
        break;
      case "sortby":
        screen();
        break;
      case "cycle":
        period = v;
        go("chart");
        break;
      case "adjust":
        adjust = v;
        go("chart");
        break;
      case "sub-index":
        indicator = v;
        chartView();
        break;
      case "main-index":
        ma = v;
        chartView();
        break;
    }
  });
  new ResizeObserver(() => chart?.resize()).observe(root);
  const login = document.querySelector("#login-tab-button");
  if (login)
    new MutationObserver(() => {
      if (
        login.getAttribute("aria-selected") === "true" ||
        login.getClientRects().length
      ) {
        pending = {};
        watch = [];
        pool = [];
        lastData = null;
        bars = [];
        lastQuote = null;
        dispose();
        main.innerHTML = "";
        $("#desk-search").value = "";
        note.textContent = "";
      }
    }).observe(login, { attributes: true });
  const visible = () => root.getClientRects().length > 0;
  new IntersectionObserver((entries) => {
    if (entries[0].isIntersecting && !main.children.length && !pending.id)
      go(new URLSearchParams(location.search).get("view")==="pulse" ? "pulse" : "home");
  }).observe(root);
  setInterval(() => {
    if (!visible() || document.hidden || pending.id) return;
    if(page==="pulse"&&$("#k-fund")&&Date.now()-(root.lastEtf||0)>=300000){root.lastEtf=Date.now();bridge("etfk",{code:$("#k-fund").value})}
    if (["home", "watch", "indices", "alerts", "health"].includes(page))
      bridge(page);
    if (page === "chart" && sub === "chart" && (chart||$("#ko-minute-view")))
      bridge("tick", { code, period, adjust });
  }, 60000);
}
