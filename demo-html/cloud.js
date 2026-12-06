"use strict";

// Set this to the public HTTPS address of the deployed Streamlit app.
const STREAMLIT_URL = "";

function openAppDialog(dialog) {
  if (dialog.open) return;
  const title = document.getElementById(dialog.getAttribute("aria-labelledby"));
  if (title) {
    title.tabIndex = -1;
    title.setAttribute("autofocus", "");
  }
  dialog.showModal();
}

function showCloudFeature(feature, description = "此功能需要连接店小二云端版。") {
  let dialog = document.querySelector("#cloud-feature");
  if (!dialog) {
    dialog = document.createElement("dialog");
    dialog.id = "cloud-feature";
    dialog.className = "cloud-feature";
    dialog.setAttribute("aria-labelledby", "cloud-feature-title");
    dialog.innerHTML = '<form method="dialog"><h2 id="cloud-feature-title"></h2>' +
      '<button aria-label="关闭">×</button><p>此功能需要连接店小二云端版。</p>' +
      '<a target="_blank" rel="noopener noreferrer">前往云端体验</a><small>云端体验链接待发布。</small></form>';
    document.body.append(dialog);
  }
  dialog.querySelector("h2").textContent = feature;
  dialog.querySelector("p").textContent = description;
  const link = dialog.querySelector("a");
  const isLocal = ["127.0.0.1", "localhost"].includes(location.hostname);
  const address = STREAMLIT_URL || (isLocal ? "http://127.0.0.1:8501/" : "");
  link.hidden = !address;
  dialog.querySelector("small").hidden = Boolean(STREAMLIT_URL);
  link.textContent = STREAMLIT_URL ? "前往云端体验" : "打开本地 Streamlit";
  if (address) link.href = address;
  openAppDialog(dialog);
}

document.addEventListener("click", event => {
  const trigger = event.target.closest("[data-cloud]");
  if (trigger) showCloudFeature(trigger.dataset.cloud);
});

function uploadPanelMarkup(shop) {
  return '<p class="sheet-shop">当前店铺：' + shop + '</p>' +
    '<div class="file-guide"><strong>导入订单</strong><p>支持 CSV 和 .xlsx。表头需包含订单号、日期、订单金额。添加下单时间可按小时分析。</p>' +
    '<strong>导入退款</strong><p>表头需包含退款单号、退款日期、退款金额。可添加退款时间、渠道和订单号。</p>' +
    '<strong>导入试做反馈</strong><p>表头需包含反馈日期、试做方案、观察结果。</p></div>' +
    '<button type="button" class="file-trigger" data-cloud="上传经营数据">选择数据文件</button>';
}
