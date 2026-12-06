const fields = {
  action: "具体做法", time: "时间", channel: "渠道",
  preparation: "需要准备", expectation: "预期变化", verify: "试做后看",
};
const tiers = ["轻量试做", "适度调整", "集中投入"];
const iconPaths = {
  receipt: "M6 3h12v18l-3-2-3 2-3-2-3 2V3ZM9 7h6m-6 4h6m-6 4h3",
  action: "M8 5H5v14h14V5h-3M9 4h6v3H9V4Zm0 9 2 2 4-4",
  time: "M20.5 12a8.5 8.5 0 1 1-17 0 8.5 8.5 0 0 1 17 0ZM12 7.5v5l3 1.5",
  channel: "M3 10l2-5h14l2 5v2a2 2 0 0 1-4 0 2.5 2.5 0 0 1-5 0 2.5 2.5 0 0 1-5 0 2 2 0 0 1-4 0v-2Zm2 4v5h14v-5m-9 5v-4h4v4",
  preparation: "M5 7h14l2 13H3L5 7Zm4 3V6a3 3 0 0 1 6 0v4",
  expectation: "M6 21V4m0 1c5-5 8 3 13 0v9c-5 3-8-5-13 0",
  verify: "M4 5v15h16M8 16v-4m4 4V9m4 7v-6",
};
function icon(name) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", iconPaths[name]);
  svg.append(path);
  return svg;
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

export default function ({ data, parentElement, setTriggerValue }) {
  const root = parentElement.querySelector("section");
  const previousScroll = Number(root.dataset.scrollLeft) || 0;
  const rail = element("div", "", "rail");
  rail.tabIndex = 0;
  rail.setAttribute("aria-label", "左右滑动查看方案");
  const dots = element("div", "", "dots");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const todoIds = new Set(data.todo_ids);
  let active = 0;
  let drag;
  const cards = data.plans.map((plan, index) => {
    const card = element("article", "", "plan");
    card.dataset.tier = tiers.indexOf(plan.tier);
    card.dataset.plan = plan.id;
    const surface = element("div", "", "surface");
    const header = element("header");
    const introRow = element("div", "", "intro-row");
    const intro = element("p", "", "intro");
    intro.append(icon("receipt"), document.createTextNode("小二整理的方案"));
    introRow.append(intro, element("span", plan.tier, "tier"));
    header.append(introRow, element("h3", plan.name));
    const body = element("dl");
    for (const [key, label] of Object.entries(fields)) {
      const field = element("div");
      const term = element("dt");
      term.append(icon(key), document.createTextNode(label));
      field.append(term, element("dd", plan[key]));
      body.append(field);
    }
    const footer = element("footer");
    const adjust = element("button", "调整这套", "adjust");
    adjust.type = "button";
    adjust.disabled = !data.interactive;
    adjust.setAttribute("aria-label", "调整这套：" + plan.name);
    adjust.setAttribute("aria-pressed", String(plan.id === data.selected));
    adjust.addEventListener("click", () => {
      setTriggerValue("adjust", plan.id);
      document.querySelector(".st-key-composer textarea")?.focus({ preventScroll: true });
    });
    const added = todoIds.has(plan.id);
    const todo = element("button", added ? "已加入待办" : "加入待办", "todo");
    todo.type = "button";
    todo.disabled = !data.interactive;
    todo.setAttribute("aria-label", todo.textContent + "：" + plan.name);
    todo.setAttribute("aria-pressed", String(added));
    todo.addEventListener("click", () => {
      todo.disabled = true;
      setTriggerValue("todo", { id: plan.id, added: !added });
    });
    footer.append(adjust, todo);
    surface.append(header, body, footer);
    card.append(surface);
    rail.append(card);
    const dot = element("button", "", "dot");
    dot.type = "button";
    dot.setAttribute("aria-label", "查看方案 " + (index + 1));
    dot.addEventListener("click", () => jump(index));
    dots.append(dot);
    return card;
  });
  function left(index) {
    const offset = cards[index].offsetLeft - cards[0].offsetLeft;
    return Math.min(offset, rail.scrollWidth - rail.clientWidth);
  }
  function update() {
    const scrollLeft = rail.scrollLeft;
    root.dataset.scrollLeft = String(scrollLeft);
    const last = cards.length - 1;
    const previousOffset = left(last - 1);
    const position = scrollLeft > previousOffset
      ? last - 1 + (scrollLeft - previousOffset) / (left(last) - previousOffset || 1)
      : scrollLeft / (left(1) || 1);
    active = Math.max(0, Math.min(last, Math.round(position)));
    cards.forEach((card, index) => {
      const distance = Math.min(1, Math.abs(index - position));
      const depth = distance * distance * (3 - 2 * distance);
      card.style.setProperty("--depth", `${depth * 10}px`);
      card.style.setProperty("--scale", 1 - depth * 0.045);
      dots.children[index].setAttribute("aria-current", String(index === active));
    });
  }
  function jump(index) {
    const target = Math.max(0, Math.min(cards.length - 1, index));
    rail.scrollTo({ left: left(target), behavior: reduced.matches ? "auto" : "smooth" });
  }
  rail.addEventListener("scroll", update, { passive: true });
  rail.addEventListener("keydown", (event) => {
    if (event.target !== rail || !["ArrowLeft", "ArrowRight"].includes(event.key)) return;
    event.preventDefault();
    jump(active + (event.key === "ArrowLeft" ? -1 : 1));
  });
  rail.addEventListener("pointerdown", (event) => {
    if (event.pointerType !== "mouse" || event.button !== 0 || event.target.closest("button")) return;
    drag = { id: event.pointerId, x: event.clientX, left: rail.scrollLeft };
  });
  rail.addEventListener("pointermove", (event) => {
    if (!drag || drag.id !== event.pointerId) return;
    const distance = event.clientX - drag.x;
    if (!drag.moved && Math.abs(distance) < 5) return;
    if (!drag.moved) {
      drag.moved = true;
      rail.setPointerCapture(event.pointerId);
      rail.classList.add("dragging");
    }
    rail.scrollLeft = drag.left - distance;
  });
  function endDrag(event) {
    if (!drag || drag.id !== event.pointerId) return;
    const moved = drag.moved;
    drag = null;
    rail.classList.remove("dragging");
    if (moved) jump(active);
  }
  rail.addEventListener("pointerup", endDrag);
  rail.addEventListener("pointercancel", endDrag);
  rail.addEventListener("pointerleave", (event) => { if (!drag?.moved) endDrag(event); });
  root.replaceChildren(rail, dots);
  const focusIndex = data.plans.findIndex((plan) => plan.id === data.focus);
  rail.scrollLeft = focusIndex >= 0 ? left(focusIndex) : previousScroll;
  update();
  if (focusIndex >= 0) {
    requestAnimationFrame(() => {
      rail.scrollIntoView({ block: "start", inline: "nearest" });
      rail.focus({ preventScroll: true });
    });
  }
}
