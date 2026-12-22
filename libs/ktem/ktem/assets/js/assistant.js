function mountAssistant() {
  const nav = document.getElementById("ko-navigation");
  const chat = document.getElementById("chat-tab");
  if (!nav || !chat || nav.querySelector("#ko-ask")) return;
  const launch = document.createElement("button");
  launch.type = "button";
  launch.id = "ko-ask";
  launch.textContent = "✧  问 AI";
  launch.setAttribute("aria-controls", "chat-tab");
  nav.append(launch);
  const bar = document.createElement("div");
  bar.id = "ko-tools";
  bar.innerHTML = `
    <div id="ko-grip"><strong>✧  研究助手</strong><span></span></div>
    <button type="button" data-act="mode">浮窗</button>
    <button type="button" data-act="size">放大</button>
    <button type="button" data-act="full" title="完整问答与引用">完整页</button>
    <button type="button" data-act="hide" aria-label="收起助手" title="收起并保留草稿">×</button>`;
  chat.prepend(bar);
  const resize = document.createElement("div");
  resize.id = "ko-resize";
  resize.title = "拖动调整窗口大小";
  chat.append(resize);
  let width = 410,
    height = 555;
  const grip = bar.querySelector("#ko-grip");
  const modeBtn = bar.querySelector('[data-act="mode"]');
  const sizeBtn = bar.querySelector('[data-act="size"]');
  const mobile = matchMedia("(max-width: 850px)");
  let opened = false,
    expanded = false,
    drag = null;
  let floating = false,
    x = null,
    y = 80,
    sheet = 0.58;
  try {
    const state = JSON.parse(localStorage.getItem("ko-assistant-layout"));
    if (state && Number.isFinite(state.x) && Number.isFinite(state.y)) {
      ({ x, y } = state);
      floating = state.floating === true;
      if (Number.isFinite(state.width) && Number.isFinite(state.height)) {
        width = Math.max(330, state.width);
        height = Math.max(300, state.height);
      }
    }
  } catch {}
  function save() {
    try {
      localStorage.setItem(
        "ko-assistant-layout",
        JSON.stringify({ floating, x, y, width, height }),
      );
    } catch {}
  }
  function label() {
    const name = chat.querySelector("#conversation-dropdown input")?.value;
    grip.querySelector("span").textContent =
      name || "当前问答 · 未自动切换公司";
    grip.title =
      (name || "当前问答") + " · 切换页面不更换资料，点击完整页查看引用";
  }
  function layout() {
    const tab = nav.querySelector("#chat-tab-button");
    const available =
      tab &&
      tab.getClientRects().length &&
      tab.getAttribute("aria-selected") !== "true";
    if (!available) opened = false;
    launch.hidden = !available || opened;
    launch.setAttribute("aria-expanded", String(opened));
    nav.classList.toggle("ko-docked", opened && !floating && !mobile.matches);
    if (!opened) {
      delete chat.dataset.assistant;
      return;
    }
    label();
    chat.dataset.assistant = mobile.matches
      ? "sheet"
      : floating
        ? "float"
        : "side";
    chat.classList.toggle("ko-large", expanded);
    modeBtn.textContent = floating ? "靠右" : "浮窗";
    sizeBtn.textContent = expanded ? "还原" : "放大";
    if (mobile.matches) {
      chat.style.setProperty("--ko-sheet", Math.round(sheet * 100) + "dvh");
    } else if (floating) {
      chat.style.setProperty("--ko-w", width + "px");
      chat.style.setProperty("--ko-h", height + "px");
      const maxX = innerWidth - chat.offsetWidth - 8;
      const maxY = innerHeight - chat.offsetHeight - 8;
      if (x === null) x = maxX - 14;
      chat.style.setProperty("--ko-x", Math.max(8, Math.min(maxX, x)) + "px");
      chat.style.setProperty("--ko-y", Math.max(8, Math.min(maxY, y)) + "px");
    }
  }
  function hide() {
    opened = false;
    layout();
    launch.focus({ preventScroll: true });
  }
  window.koOpenAssistant = () => {
    opened = true;
    layout();
    if (!mobile.matches)
      chat
        .querySelector("#chat-input textarea")
        ?.focus({ preventScroll: true });
  };
  launch.onclick = window.koOpenAssistant;
  nav.addEventListener("click", (event) => {
    const button = event.target.closest(".ko-attach");
    if (!button || (launch.hidden && !opened)) return;
    const card = button.parentElement;
    const summary = card.querySelector(".ko-summary");
    const input = chat.querySelector("#chat-input textarea");
    if (!input || !summary || input.disabled) return;
    const lines = [summary.innerText];
    for (const company of card.querySelectorAll(".ko-company")) {
      const title = company.querySelector("h3");
      if (title) lines.push(title.innerText);
      for (const metric of company.querySelectorAll(".ko-kpi")) {
        lines.push(
          Array.from(metric.children)
            .map((el) => el.innerText)
            .join(" "),
        );
      }
    }
    const context = lines.join("\n");
    window.koOpenAssistant();
    if (!input.value.includes(context)) {
      input.value =
        (input.value || "请用通俗的话解释这些业绩变化，指出需要核对的风险。") +
        "\n【页面数据，非财报原文】\n" +
        context;
      input.dispatchEvent(new Event("input", { bubbles: true }));
    }
    input.focus({ preventScroll: true });
  });
  bar.onclick = (e) => {
    switch (e.target.dataset.act) {
      case "hide":
        return hide();
      case "full":
        return nav.querySelector("#chat-tab-button")?.click();
      case "mode":
        floating = !floating;
        expanded = false;
        break;
      case "size":
        expanded = !expanded;
        break;
      default:
        return;
    }
    layout();
    save();
  };
  grip.onpointerdown = (e) => {
    if (e.button !== 0 || expanded) return;
    const rect = chat.getBoundingClientRect();
    drag = {
      dx: e.clientX,
      dy: e.clientY,
      left: rect.left,
      top: rect.top,
      height: rect.height,
    };
    grip.setPointerCapture(e.pointerId);
  };
  grip.onpointermove = (e) => {
    if (!drag) return;
    const dx = e.clientX - drag.dx,
      dy = e.clientY - drag.dy;
    if (Math.abs(dx) + Math.abs(dy) < 4) return;
    if (mobile.matches)
      sheet = Math.min(0.94, Math.max(0.3, (drag.height - dy) / innerHeight));
    else {
      floating = true;
      x = drag.left + dx;
      y = drag.top + dy;
    }
    layout();
  };
  grip.onlostpointercapture = () => {
    drag = null;
    save();
  };
  let sizing;
  resize.onpointerdown = (e) => {
    if (e.button !== 0) return;
    sizing = chat.getBoundingClientRect();
    resize.setPointerCapture(e.pointerId);
  };
  resize.onpointermove = (e) => {
    if (!sizing) return;
    const right = sizing.right;
    width = Math.min(
      right - 8,
      innerWidth * 0.96,
      Math.max(330, right - e.clientX + 8),
    );
    height = Math.min(
      innerHeight - sizing.top - 8,
      Math.max(300, e.clientY - sizing.top + 8),
    );
    x = right - width;
    y = sizing.top;
    layout();
  };
  resize.onlostpointercapture = () => {
    sizing = null;
    save();
  };
  document.addEventListener("keydown", (e) => {
    if (opened && e.key === "Escape" && !e.isComposing && !e.defaultPrevented)
      hide();
  });
  window.addEventListener("resize", layout);
  new MutationObserver(layout).observe(nav.querySelector('[role="tablist"]'), {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ["aria-selected"],
  });
  new MutationObserver(label).observe(
    chat.querySelector("#conversation-dropdown"),
    {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["value"],
    },
  );
  layout();
}
