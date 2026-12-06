"use strict";

const $ = selector => document.querySelector(selector);
const main = $("#main");
const dialog = $("#dialog");
const taskKey = () => "dianxiaoer-contest-todos" + (currentShop() === "0" ? "" : "-" + currentShop());
const shops = ['南京新街口店', '南京珠江路店'];
const currentShop = () => readLocal('dianxiaoer-contest-store', '0');
const shopDays = () => currentShop() === "0" ? DEMO_BUSINESS.days : DEMO_BUSINESS.secondStoreDays;
const statusLabels = ["待完成", "已完成", "已删除"];
const topics = [
  ["最近生意<br>怎么样？", "小二帮你梳理<strong>销售、订单和商品表现</strong>，看看有哪些变化值得关注。", ["最近销售表现如何？", "有哪些变化值得关注？", "接下来可以怎么做？"]],
  ["销售额<br>为何下降？", "是<strong>订单变少、客单价降低</strong>，还是部分商品表现变化？让小二帮你找找原因。", ["哪个环节变化最大？", "哪些商品影响最多？", "可以采取哪些改善措施？"]],
  ["哪些商品<br>值得关注？", "找出<strong>卖得好的、增长快的</strong>，以及需要调整的商品，为下一步经营提供参考。", ["哪些商品卖得最好？", "哪些商品增长更快？", "哪些商品需要调整？"]],
];
const plans = [
  { id: "counter", name: "下午主推两款现成饮品", tier: "轻量试做", action: "选两款出杯快的饮品，在收银台主动推荐。", time: "15:00–17:00", channel: "到店", verify: "对比连续 3 天同一时段的到店订单量。" },
  { id: "bundle", name: "试推下午茶双杯组合", tier: "适度调整", action: "把常卖奶茶与乌龙茶组合，先限定下午时段试卖。", time: "15:00–17:00", channel: "到店", verify: "对比组合销量和同一时段的实收客单价。" },
];
plans.push({ id: "menu", name: "调整下午时段菜单推荐", tier: "系统优化", action: "在到店菜单标出下午推荐饮品，轮换表现偏弱的品项。", time: "15:00–17:00", channel: "到店", verify: "按周记录下午时段成交单量和推荐品销量。" });
const settingsGroups = [
  ["账户与权益", ["购买套餐", "我的积分", "我的订单"]],
  ["管理", ["我的反馈"]],
  ["账号与安全", ["设置登录密码", "账号注销"]],
  ["关于应用", ["用户协议", "隐私政策", "版本号"]],
];
const savedQuestions = [
  ["今天", ["周五晚上少了 8 单，哪些地方值得看？", "我近七天的经营数据有明显下滑，给点建议。"]],
  ["昨天", ["我在南京市浦口区，想开一家餐饮店。", "最近生意有点不对劲，你帮我看看。", "哪些商品卖得最好？"]],
  ["更早", ["我想开店，有没有建议？"]]
];
let messages = [];
let phase = 0;
let taskFilter = 0;
let topic = 0;
let topicChangedAt = Date.now();
let profile = readLocal("dianxiaoer-contest-profile", { name: "林老板", signature: "认真经营，慢慢积累。" });
let tasks = readLocal(taskKey(), []);
if (!Array.isArray(tasks)) tasks = [];

function escapeText(value) {
  return String(value).replace(/[&<>"']/g, char => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[char]));
}

function icon(name) {
  const [view, paths] = DEMO_ICONS[name];
  return '<svg class="app-icon" viewBox="' + view + '" aria-hidden="true">' + paths + '</svg>';
}

function readLocal(key, fallback) {
  try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; }
}

function saveTasks() {
  try { localStorage.setItem(taskKey(), JSON.stringify(tasks)); } catch { /* session state still works */ }
}

function choice(text) {
  return '<button class="choice" type="button" data-action="scenario">' + escapeText(text) + "</button>";
}

function plansMarkup() {
  return '<section class="plans" aria-label="试做方案">' + plans.map((plan, index) => {
    const added = tasks.some(task => task.id === plan.id && !task.deleted);
    const fields = [["具体做法", "task", plan.action], ["时间", "report", plan.time],
      ["渠道", "store", plan.channel], ["需要准备", "bookmark", "确定参与试做的商品和物料。"],
      ["预期变化", "sparkle", "观察下午时段的经营表现。"], ["试做后看", "chart", plan.verify]];
    return '<article class="plan" data-tier="' + index + '"><div class="plan-heading"><span>' + icon("report") +
      '小二整理的方案</span><small>' + plan.tier + '</small></div><h3>' + plan.name + '</h3><dl>' +
      fields.map(([label, symbol, value]) => '<div><dt>' + icon(symbol) + label + '</dt><dd>' + value + '</dd></div>').join("") +
      '</dl><div class="plan-actions"><button type="button" data-action="add-plan" data-id="' + plan.id + '"' +
      (added ? ' disabled>已加入待办' : '>加入待办') + '</button><button type="button" data-cloud="调整试做方案">调整这套</button></div></article>';
  }).join("") + '</section><div class="plan-dots" aria-label="选择试做方案">' + plans.map((plan, index) =>
    '<button type="button" data-action="plan-dot" data-id="' + index + '" aria-label="' + plan.name +
    '" aria-pressed="' + (index === 0) + '"></button>').join("") + '</div>';
}

function renderHome() {
  $("#upload").hidden = Boolean(messages.length);
  if (!messages.length) {
    const [heading, summary, questions] = topics[topic];
    const image = topic === 0 ? "mascot.svg" : "mascot-" + topic + ".svg";
    main.innerHTML = '<article class="insight"><div class="topic-lead"><img src="assets/' + image +
      '" alt="店小二经营助手"><p class="kicker">' + icon("sparkle") + '小二洞察</p><h2>' + heading +
      '</h2></div><p class="copy">' + summary + '</p><div class="insight-choices">' + questions.map(choice).join("") +
      '</div><div class="topic-dots" aria-label="切换小二洞察">' + topics.map((_, index) =>
        '<button type="button" data-action="topic" data-id="' + index + '" aria-label="话题 ' + (index + 1) +
        '" aria-pressed="' + (index === topic) + '"></button>').join("") + '</div></article>';
    return;
  }
  main.innerHTML = messages.map(message => '<p class="message ' + message.role + '">' +
    (message.role === "ai" ? "<b>小二 · 模拟回复</b>" : "") + escapeText(message.text) + "</p>").join("");
  if (phase === 1) main.insertAdjacentHTML("beforeend", '<div class="suggestions">' + choice("先看下午到店订单") + choice("先看整体销售") + "</div>");
  if (phase === 2) main.insertAdjacentHTML("beforeend", '<div class="suggestions">' + choice("生成试做方案") + "</div>");
  if (phase === 3) {
    main.insertAdjacentHTML("beforeend", plansMarkup());
    bindPlanRail(main.querySelector(".plans"));
  }
  main.scrollTop = main.scrollHeight;
}

function bindPlanRail(rail) {
  const cards = [...rail.children];
  const dots = main.querySelectorAll(".plan-dots button");
  const left = index => Math.min(rail.scrollWidth - rail.clientWidth, cards[index].offsetLeft - cards[0].offsetLeft);
  const nearest = () => cards.reduce((best, _, index) =>
    Math.abs(left(index) - rail.scrollLeft) < Math.abs(left(best) - rail.scrollLeft) ? index : best, 0);
  let gesture = null;
  let swallowClick = false;

  rail.addEventListener("scroll", () => {
    const selected = nearest();
    dots.forEach((dot, index) => dot.setAttribute("aria-pressed", String(index === selected)));
  }, { passive: true });
  rail.addEventListener("pointerdown", event => {
    if (!event.isPrimary || event.button !== 0) return;
    swallowClick = false;
    gesture = { id: event.pointerId, x: event.clientX, y: event.clientY, start: rail.scrollLeft,
      card: nearest(), dragging: false };
  });
  rail.addEventListener("pointermove", event => {
    if (!gesture || gesture.id !== event.pointerId) return;
    const dx = event.clientX - gesture.x;
    if (!gesture.dragging) {
      if (Math.abs(dx) < 7) return;
      if (Math.abs(event.clientY - gesture.y) > Math.abs(dx)) { gesture = null; return; }
      gesture.dragging = true;
      rail.classList.add("is-dragging");
      rail.setPointerCapture(event.pointerId);
    }
    rail.scrollLeft = gesture.start - dx;
  });
  const finish = event => {
    if (!gesture || gesture.id !== event.pointerId) return;
    const { dragging, x, card } = gesture;
    gesture = null;
    if (!dragging) return;
    swallowClick = true;
    rail.classList.remove("is-dragging");
    const delta = event.clientX - x;
    const index = event.type === "pointerup" && Math.abs(delta) > 35
      ? Math.max(0, Math.min(cards.length - 1, card - Math.sign(delta)))
      : nearest();
    rail.scrollTo({ left:left(index), behavior:matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
  };
  rail.addEventListener("pointerup", finish);
  rail.addEventListener("pointercancel", finish);
  rail.addEventListener("pointerleave", () => { if (!gesture?.dragging) gesture = null; });
  rail.addEventListener("click", event => {
    if (!swallowClick || event.detail === 0) return;
    swallowClick = false;
    event.preventDefault();
    event.stopPropagation();
  }, true);
}

function presetReplies() {
  const values = DEMO_BUSINESS;
  const days = shopDays();
  const recent = days.slice(-7);
  const prior = days.slice(-14, -7);
  const now = values.totals(recent);
  const before = values.totals(prior);
  const average = data => data.sales / data.orders;
  const difference = (current, previous) => {
    const change = (current / previous - 1) * 100;
    return (change >= 0 ? "+" : "") + change.toFixed(1) + "%";
  };
  const products = values.productTotals.map(([name], index) => ({
    name,
    sold: recent.reduce((total, day) => total + day.products[index].units, 0),
    previous: prior.reduce((total, day) => total + day.products[index].units, 0),
    sales: recent.reduce((total, day) => total + day.products[index].sales, 0),
    previousSales: prior.reduce((total, day) => total + day.products[index].sales, 0)
  }));
  const top = [...products].sort((a,b) => b.sold - a.sold).slice(0,3);
  const growth = [...products].sort((a,b) => (b.sold - b.previous) - (a.sold - a.previous));
  const impact = [...products].sort((a,b) => Math.abs(b.sales - b.previousSales) - Math.abs(a.sales - a.previousSales)).slice(0,2);
  const slow = [...products].sort((a,b) => a.sold - b.sold)[0];
  const sales = difference(now.sales, before.sales), orders = difference(now.orders, before.orders);
  const ticket = difference(average(now), average(before));
  return [
    "最近 7 天实收 " + values.money(now.sales) + "、成交 " + now.orders + " 单，客单价 " + values.money(Number(average(now).toFixed(2))) + "。相比前 7 天，实收 " + sales + "，订单量 " + orders + "。",
    "最近 7 天，实收变化 " + sales + "，订单量变化 " + orders + "，客单价变化 " + ticket + "。可以先从变化更大的那项下手，再对比同一时段的到店和外卖。",
    "先挑下午一个固定时段，用两款好出杯的常卖饮品做收银推荐。连续试 3 天，记录推荐后是否成交，再和试做前的同一时段对比。",
    "按同样长度对比，订单量变化 " + orders + "，客单价变化 " + ticket + "。两项里，" + (Math.abs(parseFloat(orders)) >= Math.abs(parseFloat(ticket)) ? "订单量" : "客单价") + "的变化幅度更大，可以先查这一项。",
    "与前 7 天相比，实收变化较大的两款是" + impact.map(item => item.name + "（" + values.money(item.previousSales) + " → " + values.money(item.sales) + "）").join("、") + "。优先核对这两款有没有缺货、下架或促销调整。",
    "如果下午到店单量偏弱，可以先做收银推荐，再考虑双杯搭配。一次只改一个环节，分别记下成交单量和实收客单价，方便判断哪种做法有效。",
    "按最近 7 天销量排序，前三是" + top.map(item => item.name + "（" + item.sold + " 件）").join("、") + "。可以优先给这几款确保备货和出杯速度。",
    "按最近 7 天和前 7 天的销量差排序，" + growth.slice(0,2).map(item => item.name + "从 " + item.previous + " 件变为 " + item.sold + " 件").join("，") + "。先核对是否受活动或上架天数影响，再安排备货。",
    slow.name + "最近 7 天卖出 " + slow.sold + " 件，在这组商品里销量最低。可以先调整时段、陈列或推荐位置，每次只改一项，再看下一周的结果。"
  ];
}

function ask(text) {
  text = text.trim();
  if (!text) return;
  const selected = topics.flatMap(([, , questions]) => questions).indexOf(text);
  const followUp = phase === 1 && ["先看下午到店订单", "先看整体销售"].includes(text);
  const planRequest = phase === 2 && text === "生成试做方案";
  if (selected === -1 && !followUp && !planRequest) return;
  messages.push({ role: "you", text });
  let reply;
  if (selected !== -1) {
    phase = selected === 0 ? 1 : 2;
    reply = presetReplies()[selected];
  } else if (followUp) {
    phase = 2;
    const recent = DEMO_BUSINESS.totals(shopDays().slice(-7));
    reply = text.includes("整体")
      ? "截至 12 月 6 日，最近 7 天实收 " + DEMO_BUSINESS.money(recent.sales) + "、成交 " + recent.orders + " 单。接下来可以选下午到店时段试两种做法。"
      : "演示案例里，15:00–17:00 的到店订单从前一周 36 单降到 28 单，少了 8 单。可以先从收银推荐和双杯组合里选一个小步试做。";
  } else {
    phase = 3;
    reply = "可以优先试「下午主推两款现成饮品」。它沿用现有菜单，执行起来更快。把想试的方案加入每日待办即可。";
  }
  messages.push({ role: "ai", text: reply });
  renderHome();
}

function renderTodos() {
  const active = tasks.filter(task => !task.deleted);
  const completed = active.filter(task => task.done).length;
  const visible = tasks.filter(task => (task.deleted ? 2 : task.done ? 1 : 0) === taskFilter);
  main.innerHTML = '<section class="summary"><small>' + shops[currentShop()] + '</small><h2>' +
    (active.length > completed ? "还有 " + (active.length - completed) + " 项待完成" : active.length ? "待办都完成啦" : "暂无待办") +
    '</h2><p class="meta">已完成 ' + completed + " 项 · 共 " + active.length +
    ' 项</p><img src="assets/todo-mascot.png" alt=""></section><div class="segment" aria-label="待办状态">' +
    statusLabels.map((label, index) => '<button type="button" data-action="filter-task" data-id="' + index +
      '" aria-pressed="' + (taskFilter === index) + '">' + label + "</button>").join("") + '</div>' +
    (visible.length ? visible.map(task => {
      const id = escapeText(task.id);
      return '<article class="task">' + (task.deleted ? "" : '<button data-action="done" data-id="' + id +
        '" aria-label="标记完成"' + (task.done ? " disabled>" : ">") + icon(task.done ? "done" : "circle") + '</button>') +
        '<div class="task-text">' + escapeText(task.name) + (task.time ? '<p class="meta">' + escapeText(task.time + " · " + task.channel) + "</p>" : "") +
        '</div>' + (plans.some(plan => plan.id === task.id) ? '<button class="source" data-action="source">查看原方案</button>' : "") +
        '<button data-action="' + (task.deleted ? 'restore' : 'delete') + '" data-id="' + id +
        '" aria-label="' + (task.deleted ? '恢复' : '删除') + '">' + icon(task.deleted ? 'restore' : 'trash') + '</button></article>';
    }).join("") : '<p class="empty">暂无' + statusLabels[taskFilter] + '的待办</p>') +
    '<button class="floating primary" data-action="new-task">' + icon("plus") + '新建待办</button>';
}

function route() {
  if ($("#phone").classList.contains("drawer-open")) closeDrawer();
  if (location.hash === "#mine") { location.replace("experience.html#mine"); return; }
  const view = ["#todos", "#settings"].includes(location.hash) ? location.hash.slice(1) : "home";
  $("#phone").dataset.view = view;
  $("#heading").textContent = {home:"店小二", todos:"每日待办", settings:"设置"}[view];
  $("#menu").hidden = view !== "home";
  $("#back").hidden = view === "home";
  $("#composer").hidden = view !== "home";
  $("nav").hidden = view !== "home";
  $("#tab-home").setAttribute("aria-current", "page");
  if (view === "todos") renderTodos();
  else if (view === "settings") {
    main.innerHTML = settingsGroups.map(([title, items]) => '<section class="settings-group"><p>' + title + '</p><div>' +
      items.map(item => item === "版本号" ? '<div>版本号<span>v0.1.0</span></div>' :
        '<button type="button" data-cloud="' + item + '">' + item + icon("chevron") + '</button>').join("") + '</div></section>').join("");
  } else renderHome();
}

function openDrawer() {
  const phone = $("#phone");
  phone.querySelector(".drawer-shell")?.remove();
  const storedProfile = readLocal("dianxiaoer-contest-profile", profile);
  const groups = savedQuestions.map(([title, questions]) => '<div class="history-group">' + title + '</div><ul>' +
    questions.map(question => '<li class="drawer-thread">' + icon("chat") + '<span>' + escapeText(question) + '</span></li>').join("") +
    '</ul>').join("");
  phone.insertAdjacentHTML("beforeend", '<div class="drawer-shell"><button type="button" class="drawer-scrim" data-action="collapse-drawer" aria-label="收起侧栏"></button>' +
    '<aside class="drawer-page" aria-label="对话侧栏"><div class="drawer-profile"><div class="mine-avatar">' +
    (storedProfile.photo ? '<img alt="" src="' + escapeText(storedProfile.photo) + '">' : escapeText([...storedProfile.name][0])) +
    '</div><div><strong>' + escapeText(storedProfile.name) + '</strong><p>让每一家店，都有好帮手</p></div></div>' +
    '<p class="drawer-label">当前店铺</p><label class="drawer-shop">' + icon("store") +
    '<select id="drawer-store" aria-label="当前店铺"><option value="0">南京新街口店</option><option value="1">南京珠江路店</option></select>' + icon("chevron") + '</label>' +
    '<p class="drawer-history-title">对话记录</p><div class="drawer-history">' + groups + '</div>' +
    '<button class="new-chat" data-action="reset">' + icon("plus") + '新建对话</button>' +
    '<div class="drawer-footer"><span>各店铺的数据、对话和待办独立保存</span><button type="button" aria-label="设置" data-action="settings">' +
    icon("settings") + '</button></div></aside></div>');
  const shop = $("#drawer-store");
  shop.value = readLocal("dianxiaoer-contest-store", "0");
  shop.onchange = () => {
    try { localStorage.setItem("dianxiaoer-contest-store", JSON.stringify(shop.value)); } catch {}
    messages = [];
    phase = 0;
    tasks = readLocal(taskKey(), []);
    renderHome();
    openDrawer();
  };
  phone.classList.add("drawer-open");
  for (const el of [$("#main"), $("#composer"), $("#phone nav"), $("#phone header")]) el.inert = true;
}
function closeDrawer() {
  $("#phone .drawer-shell")?.remove();
  $("#phone").classList.remove("drawer-open");
  for (const el of [$("#main"), $("#composer"), $("#phone nav"), $("#phone header")]) el.inert = false;
}

function sheet(title, contents, kind = "") {
  dialog.dataset.kind = kind;
  dialog.replaceChildren($("#sheet-heading").content.cloneNode(true));
  dialog.querySelector("h2").textContent = title;
  dialog.insertAdjacentHTML("beforeend", '<div class="sheet-body">' + contents + '</div>');
  openAppDialog(dialog);
}

function report() {
  const done = tasks.filter(task => task.done && !task.deleted);
  sheet("今日经营日报", '<div class="receipt"><div class="receipt-pending" role="status">' +
    icon("report") + '<p>小二正在整理经营日报，请稍后～</p></div></div>', "receipt");
  const pending = $(".receipt-pending");
  window.setTimeout(() => {
    if (!dialog.open || !pending.isConnected) return;
    const header = dialog.querySelector(".sheet-head");
    header.insertAdjacentHTML("beforeend", '<p class="receipt-subtitle">' + shops[currentShop()] + ' · 2026/12/06</p>');
    const today = DEMO_BUSINESS.totals(shopDays().slice(-1));
    pending.outerHTML = '<section><h3>' + icon("chart") + '经营概览</h3><p>今日实收 ' + DEMO_BUSINESS.money(today.sales) +
      '，成交 ' + today.orders + ' 单，实收客单价 ' + DEMO_BUSINESS.money(Number((today.sales / today.orders).toFixed(2))) + '。</p></section>' +
      '<section><h3>' + icon("task") + '今日行动</h3><p>' +
      (done.length ? escapeText(done.map(task => task.name).slice(0, 2).join("、")) : "今日暂无已完成的待办。") +
      '</p></section><section><h3>' + icon("report") + '下次看什么</h3><p>试做前后各选一个同类时段，记录并对比成交订单数。</p></section>';
  }, 500);
}

document.addEventListener("click", event => {
  const button = event.target.closest("button[data-action]");
  if (!button) return;
  const { action, id } = button.dataset;
  if (action === "scenario") {
    $("#question").value = "";
    updateComposer();
    ask(button.textContent.trim());
  } else if (action === "topic") {
    topic = Number(id);
    topicChangedAt = Date.now();
    renderHome();
    main.querySelector('[data-action="topic"][aria-pressed="true"]')?.focus({ preventScroll: true });
  } else if (action === "menu") {
    openDrawer();
  } else if (action === "collapse-drawer") {
    closeDrawer();
  } else if (action === "settings") {
    closeDrawer();
    location.hash = "settings";
  } else if (action === "reset") {
    messages = [];
    phase = 0;
    topic = 0;
    topicChangedAt = Date.now();
    closeDrawer();
    renderHome();
  } else if (action === "upload") {
    sheet("上传经营数据", uploadPanelMarkup(shops[currentShop()]), "upload");
  } else if (action === "mic" || action === "camera") {
    showCloudFeature(button.getAttribute("aria-label"));
  } else if (action === "report") report();
  else if (action === "close") dialog.close();
  else if (action === "new-task") sheet("新建待办", '<form id="todo-form"><textarea aria-label="待办内容" name="name" maxlength="80" placeholder="输入待办内容" required></textarea><button class="primary">创建待办</button></form>', "todo");
  else if (action === "source") {
    if (phase !== 3) {
      phase = 3;
      messages.push({ role: "ai", text: "这是已加入待办的演示试做方案。" });
    }
    location.hash = "home";
  } else if (action === "filter-task") {
    taskFilter = Number(id);
    renderTodos();
  } else if (action === "plan-dot") {
    const rail = main.querySelector(".plans");
    const card = rail.children[Number(id)];
    rail.scrollTo({ left:card.offsetLeft - rail.children[0].offsetLeft });
  } else if (action === "add-plan") {
    const plan = plans.find(item => item.id === id);
    const existing = tasks.find(task => task.id === id);
    if (existing) existing.deleted = false;
    else if (plan) tasks.push({ id, name: plan.name, time: plan.time, channel: plan.channel, done: false, deleted: false });
    saveTasks();
    button.textContent = "已加入待办";
    button.disabled = true;
  } else {
    const task = tasks.find(item => item.id === id);
    if (!task) return;
    if (action === "done") task.done = true;
    if (action === "delete") task.deleted = true;
    if (action === "restore") task.deleted = false;
    saveTasks();
    renderTodos();
  }
});

document.addEventListener("submit", event => {
  if (event.target.id === "chat-form") {
    event.preventDefault();
    if ($("#question").value.trim()) showCloudFeature("自由问答",
      "这份 HTML 可体验首页「小二洞察」里的 9 个预设问题。想输入自己的经营问题，请打开店小二完整版。");
  } else if (event.target.id === "todo-form") {
    event.preventDefault();
    const name = new FormData(event.target).get("name").trim();
    if (!name) return;
    tasks.push({ id: "manual-" + Date.now(), name, done: false, deleted: false });
    saveTasks();
    taskFilter = 0;
    dialog.close();
    renderTodos();
  }
});

$("#back").onclick = () => { location.hash = "home"; };
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && $("#phone").classList.contains("drawer-open")) closeDrawer();
});
function updateComposer() {
  const typing = Boolean($("#question").value.trim());
  $(".send").hidden = !typing;
  $("#camera").hidden = typing;
}
document.querySelectorAll("[data-icon]").forEach(element => { element.innerHTML = icon(element.dataset.icon); });
$("#question").addEventListener("input", updateComposer);
window.setInterval(() => {
  if ($("#phone").dataset.view === "home" && !messages.length && !dialog.open
      && !$("#phone").classList.contains("drawer-open")
      && !matchMedia("(prefers-reduced-motion: reduce)").matches
      && !main.contains(document.activeElement) && Date.now() - topicChangedAt >= 4800) {
    topic = (topic + 1) % topics.length;
    topicChangedAt = Date.now();
    renderHome();
  }
}, 400);
window.addEventListener("hashchange", route);
route();
