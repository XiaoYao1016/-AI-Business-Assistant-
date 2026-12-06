const scrollPositions = new Map();

export default function ({ data, parentElement }) {
  const chat = parentElement.closest(".st-key-business-chat");
  if (!chat) return;

  const saved = scrollPositions.get(data.thread);
  const sameView = chat.dataset.chatThread === data.thread;
  let pinned = !data.focusPlan && (!saved || saved.pinned || saved.count < data.count);

  function scrollToEnd() {
    chat.scrollTop = chat.scrollHeight;
  }

  function remember() {
    if (!chat.clientHeight) return;
    pinned = chat.scrollHeight - chat.clientHeight - chat.scrollTop <= 4;
    scrollPositions.set(data.thread, { top: chat.scrollTop, pinned, count: data.count });
  }

  if (pinned) {
    scrollToEnd();
  } else if (!sameView && !data.focusPlan) {
    chat.scrollTop = saved.top;
  }
  chat.dataset.chatThread = data.thread;
  if (!data.focusPlan) remember();

  function followNewContent() {
    if (pinned && chat.clientHeight) scrollToEnd();
  }

  chat.addEventListener("scroll", remember, { passive: true });
  const size = new ResizeObserver(followNewContent);
  size.observe(chat);
  if (chat.firstElementChild) size.observe(chat.firstElementChild);
  const content = new MutationObserver(followNewContent);
  content.observe(chat, { childList: true, subtree: true });

  return () => {
    chat.removeEventListener("scroll", remember);
    size.disconnect();
    content.disconnect();
  };
}
