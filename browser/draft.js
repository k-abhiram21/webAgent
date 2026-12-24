// Serialized by chrome.scripting. Only interact with the editable draft.
async function fillChatGPTDraft(text, expectedURL) {
  if (location.origin !== "https://chatgpt.com" || location.href !== expectedURL ||
      document.visibilityState !== "visible") return "changed";
  const box = document.getElementById("prompt-textarea");
  if (!box || !box.getClientRects().length || box.getAttribute("aria-disabled") === "true")
    return "missing";
  const textarea = box.tagName === "TEXTAREA";
  if (textarea ? box.disabled || box.readOnly : !box.isContentEditable) return "missing";
  const value = () => textarea ? box.value : box.innerText;
  if (value().trim() || box.querySelector("img, [contenteditable=false]")) return "occupied";
  box.focus();
  if (document.activeElement !== box || value().trim()) return "occupied";
  if (!textarea) {
    const selection = window.getSelection();
    selection.selectAllChildren(box);
    selection.collapseToStart();
  }
  // Chromium's editor applies plain text with an input event and undo history.
  // Never retry a partial insertion or fall back to changing the page's HTML.
  if (!document.execCommand("insertText", false, text)) return "check";
  await new Promise(resolve => setTimeout(resolve, 180));
  if (location.href !== expectedURL || !box.isConnected) return "check";
  const normalize = s => s.replace(/\r\n?/g,"\n").replace(/\u00a0/g," ");
  const expected = normalize(text);
  const actual = normalize(value());
  if (actual === expected) return "ok";
  // ProseMirror renders sibling paragraphs with extra spacing in innerText.
  if (!textarea && [...box.childNodes].every(node => node.tagName === "P")) {
    const lines = [...box.children].map(p => p.innerHTML === "<br>" ? "" : p.innerText);
    if (normalize(lines.join("\n")) === expected) return "ok";
  }
  return "check";
}

async function insertDraft(text) {
  try {
    const [tab] = await chrome.tabs.query({active:true, currentWindow:true});
    if (!tab?.url || new URL(tab.url).origin !== "https://chatgpt.com") return "access";
    const [frame] = await chrome.scripting.executeScript({
      target:{tabId:tab.id}, func:fillChatGPTDraft, args:[text, tab.url]
    });
    return frame?.result || "check";
  } catch {
    return "check";
  }
}

const draftErrors = {
  access: "Open ChatGPT and click the WebAgent toolbar icon there to grant temporary access.",
  occupied: "The draft is not empty. Send or clear it first.",
  missing: "No editable ChatGPT draft found. Try Copy or drag instead.",
  changed: "The active chat changed. Check the tab and try again.",
  check: "Could not verify insertion. Check the draft before retrying. Progress unchanged."
};
