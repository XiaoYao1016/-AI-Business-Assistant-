export default function ({ parentElement }) {
  const shell = parentElement.closest('[data-testid="stMainBlockContainer"]');
  if (!shell) return;

  function begin(event) {
    const button = event.target.closest(".st-key-bottom-nav button");
    const control = button?.closest('[class*="st-key-nav-"]');
    const prefix = "st-key-nav-";
    const target = [...(control?.classList ?? [])].find(name => name.startsWith(prefix))?.slice(prefix.length);
    const ready = shell.querySelector("[data-screen-ready]")?.dataset.screenReady;
    if (!target || button.disabled || (!shell.dataset.screenPending && ready?.startsWith(target + "-"))) return;
    shell.dataset.screenPending = target;
  }

  function finish() {
    const target = shell.dataset.screenPending;
    if (!target) return;
    const incoming = shell.querySelector("[data-screen-start]")?.dataset;
    const started = incoming?.screenStart;
    const ready = shell.querySelector("[data-screen-ready]")?.dataset.screenReady;
    if (started?.startsWith(target + "-") && (incoming.screenProgressive === "true" || started === ready)) {
      delete shell.dataset.screenPending;
    }
  }

  shell.addEventListener("click", begin, true);
  const changes = new MutationObserver(finish);
  changes.observe(shell, {
    subtree: true, childList: true, attributes: true,
    attributeFilter: ["data-screen-start", "data-screen-ready"],
  });
  return () => {
    shell.removeEventListener("click", begin, true);
    changes.disconnect();
  };
}
