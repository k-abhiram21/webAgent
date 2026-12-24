// Serialized by chrome.scripting. Only interact with the editable draft.
async function fillChatDraft(text, expectedURL) {
  const gemini = location.origin === "https://gemini.google.com";
  if ((!gemini && location.origin !== "https://chatgpt.com") || location.href !== expectedURL ||
      document.visibilityState !== "visible") return "changed";
  // Current ChatGPT uses an unnamed ProseMirror editor with an accessible
  // label. Older pages used an ID, sometimes retained on a hidden textarea.
  const selectors = gemini ? [
    'rich-textarea .ql-editor[role="textbox"][contenteditable="true"]',
    '[role="textbox"][aria-label="Enter a prompt for Gemini" i][contenteditable="true"]'
  ] : [
    "#prompt-textarea",
    '[role="textbox"][aria-label="Ask ChatGPT" i]',
    'textarea[placeholder="Ask ChatGPT" i]',
    'form .ProseMirror[role="textbox"][contenteditable="true"]'
  ];
  const candidates = [...document.querySelectorAll(selectors.join(","))].filter(node =>
    node.getClientRects().length && node.checkVisibility({visibilityProperty:true}) &&
    !node.closest('[inert], [aria-hidden="true"], [aria-disabled="true"]') &&
    (node.tagName === "TEXTAREA" ? !node.disabled && !node.readOnly : node.isContentEditable)
  );
  if (!candidates.length) return "missing";
  if (candidates.length > 1) return "ambiguous";
  const [box] = candidates;
  const textarea = box.tagName === "TEXTAREA";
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

async function insertDraft(text, target) {
  try {
    const [tab] = await chrome.tabs.query({active:true, currentWindow:true});
    if (target && (tab?.id !== target.id || tab?.url !== target.url)) return "changed";
    if (!tab?.url || !["https://chatgpt.com","https://gemini.google.com"].includes(new URL(tab.url).origin)) return "access";
    const [frame] = await chrome.scripting.executeScript({
      target:{tabId:tab.id}, func:fillChatDraft, args:[text, tab.url]
    });
    return frame?.result || "check";
  } catch {
    return "check";
  }
}

const draftErrors = {
  access: "Open ChatGPT or Gemini and click the WebAgent toolbar icon there to grant temporary access.",
  occupied: "The draft is not empty. Send or clear it first.",
  ambiguous: "Multiple editors found. Close extra editors or use Copy.",
  missing: "No editable chat draft found. Try Copy or drag instead.",
  changed: "The active chat changed. Check the tab and try again.",
  check: "Could not verify insertion. Check the draft before retrying. Progress unchanged."
};
