"use strict";

const routes = ["index.html", "dashboard.html", "experience.html", "experience.html#mine"];
const sectionIcons = ["chat", "chart", "book", "user"];
const tabs = document.querySelectorAll(".app-nav .app-tab, .nav-item");
if (tabs.length === 4) tabs.forEach((tab, index) => {
  const link = document.createElement("a");
  link.className = tab.className;
  link.href = routes[index];
  link.style.textDecoration = "none";
  if (tab.hasAttribute("aria-current")) link.setAttribute("aria-current", "page");
  const [viewBox, paths] = DEMO_ICONS[sectionIcons[index]];
  link.innerHTML = '<svg aria-hidden="true" viewBox="' + viewBox + '">' + paths + '</svg>';
  link.append(document.createTextNode(tab.textContent.trim()));
  tab.replaceWith(link);
});
const frame = document.querySelector(".app, #phone");
frame.insertAdjacentHTML("afterbegin", DEMO_STATUS);
frame.insertAdjacentHTML("beforeend", '<div class="safe" aria-hidden="true"><i></i></div>');
if (frame.id === "phone") frame.dispatchEvent(new Event("navigation-ready"));

