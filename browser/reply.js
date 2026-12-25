// Runs in the isolated world of the explicitly granted, foreground chat tab.
// During status checks only a state and length leave the page.
async function inspectChat(url, expected, collect, summary=false, exact=false) {
  const gem = location.origin === "https://gemini.google.com";
  const current = () => (gem || location.origin === "https://chatgpt.com") &&
    location.href === url && document.visibilityState === "visible";
  const visible = node => node.getClientRects().length &&
    !node.closest('[hidden],[aria-hidden="true"],[inert]') && node.checkVisibility({visibilityProperty:true});
  const all = selector => [...document.querySelectorAll(selector)].filter(visible);
  const read = () => {
    if (!current()) return {state:"changed"};
    if (all('button[data-testid="stop-button"],button[aria-label^="Stop response" i],button[aria-label^="Stop generating" i],button[aria-label="Stop streaming" i]').length)
      return {state:"generating"};
    let messages;
    if (gem) {
      messages = all("user-query, model-response").map(n => [n,n.matches("user-query")]);
    } else {
      messages = all('[data-message-author-role="user"],[data-message-author-role="assistant"]')
        .map(n=>[n,n.dataset.messageAuthorRole==="user"]);
      if (!messages.length) {
        messages = all("h4").filter(h=>/^(You|ChatGPT) said:$/i.test(h.innerText.trim()))
          .map(h=>[h.parentElement,/^You/i.test(h.innerText.trim())]);
      }
    }
    const last = messages.at(-1);
    if (!last || last[1]) return {state:"waiting"};
    const user = messages.at(-2);
    if (!user?.[1]) return {state:"unknown"};
    const normalize = text => text.replace(/[\s\u200b]/g,"");
    // The author container can include a collapse toggle or editing controls.
    // Compare the entire message, including the unique turn marker, without
    // counting those controls. Never match an arbitrary child or a prefix.
    const clean = text => normalize(text.replace(/^You said:?\s*/i,"")
      .replace(/\s*Show (?:more|less)\s*$/i,""));
    const sent = clean(user[0].innerText);
    const wanted = normalize(expected);
    // ChatGPT renders fenced examples and inline code in *user* messages.
    // Account only for delimiters backed by the corresponding DOM code node.
    const matches = text => exact ? text===wanted : text.includes(wanted);
    const renderedMatch = text => {
      if(gem || !expected.includes("`")) return false;
      const nodes=[...user[0].querySelectorAll("code")];
      if(!nodes.length) return false;
      let count=0, valid=true;
      const rendered=expected.replace(/^```(?:xml)?[ \t]*\r?\n([\s\S]*?)^```[ \t]*\r?$|(?<!`)`([^`\n]+)`(?!`)/gm,
        (original,block,inline)=>{
          const node=nodes[count++];
          const body=block ?? inline;
          if(!node || Boolean(node.closest("pre"))!==(block!==undefined) ||
             normalize(node.textContent)!==normalize(body)) valid=false;
          return body;
        });
      return valid && count===nodes.length && text===normalize(rendered);
    };
    if (!matches(sent) && !renderedMatch(sent)) {
      const copy=user[0].cloneNode?.(true);
      if(!copy) return {state:"mismatch"};
      copy.querySelectorAll('button,[role="button"],[aria-hidden="true"],[hidden],svg').forEach(n=>n.remove());
      // Gemini prepends a second, truncated copy of the prompt for screen
      // readers, even when the complete message is present below it.
      if(gem) copy.querySelectorAll("h5.cdk-visually-hidden.screen-reader-user-query-label")
        .forEach(n=>n.remove());
      const plain=clean(copy.textContent || "");
      if(!matches(plain) && !renderedMatch(plain)) return {state:"mismatch"};
    }
    const root = last[0];
    const body = gem ? root.querySelector("message-content") || root : root;
    const blocks = [...body.querySelectorAll("pre")].filter(visible);
    const whole = body.innerText.replace(/^(?:Gemini|ChatGPT) said:?\s*/i,"").trim();
    if (!whole || /^(You stopped this response|Something went wrong|Response stopped|Error generating a response)/i.test(whole))
      return {state:"unknown"};
    let text = whole;
    // Rendered headings lose their Markdown markers in innerText. Only
    // restore known checkpoint headings and never discard surrounding text.
    if (summary && !/<\/?opencode:/i.test(whole)) {
      if (blocks.length===1 && blocks[0].innerText.includes("## Objective")) {
        const extra=whole.replace(blocks[0].innerText,"").trim();
        if (/^(?:markdown|md|plaintext)?\s*(?:copy code)?$/i.test(extra))
          text=blocks[0].querySelector("code")?.innerText || blocks[0].innerText;
      }
      text=text.replace(/^(Objective|Requirements|Decisions|Work State|Next Move|Relevant Files|Important Context)[ \t]*$/gm,"## $1");
    }
    if (/<\/?opencode:/i.test(whole)) {
      if (blocks.length>1) return {state:"ambiguous"};
      if (blocks.length) {
        const block = blocks[0];
        const extra = whole.replace(block.innerText,"").trim();
        if (!/^(?:xml|html|text|json|plaintext)?\s*(?:copy code)?$/i.test(extra)) return {state:"ambiguous"};
        text = (block.querySelector("code") || block).innerText.trim();
      }
      if (!/^<opencode:tools?\b[\s\S]*<\/opencode:tools?>$/i.test(text)) return {state:"incomplete"};
    }
    if (text.length>60000) return {state:"large"};
    return {state:"ready",text};
  };
  const first=read();
  if(first.state!=="ready") return first;
  if(!collect) return {state:"ready",size:first.text.length};
  await new Promise(resolve=>setTimeout(resolve,850));
  const second=read();
  if(second.state!=="ready") return second;
  return first.text===second.text ? second : {state:"generating"};
}

const chatLink = (() => {
  const key = item => "webagent.chat."+(item.session || item.id);
  const load = item => JSON.parse(localStorage.getItem(key(item)) || "null");
  const forget = item => localStorage.removeItem(key(item));
  const path = url => new URL(url).pathname.replace(/\/$/,"");
  const fresh = url => ["","/app"].includes(path(url));
  function matches(link,tab,turn) {
    if (!link) return true;
    if (link.id!==tab.id || link.origin!==new URL(tab.url).origin) return false;
    return link.path===path(tab.url) || (link.turn===turn && link.fresh && !fresh(tab.url));
  }
  function remember(item,tab) {
    const keys=Object.keys(localStorage).filter(k=>k.startsWith("webagent.chat."));
    if(keys.length>=12 && !load(item)) localStorage.removeItem(keys[0]);
    localStorage.setItem(key(item),JSON.stringify({id:tab.id,origin:new URL(tab.url).origin,
      path:path(tab.url),fresh:fresh(tab.url),turn:item.turn}));
  }
  async function active(item, manualInsert=false) {
    const [tab]=await chrome.tabs.query({active:true,currentWindow:true});
    if(!tab?.url || !["https://chatgpt.com","https://gemini.google.com"].includes(new URL(tab.url).origin))
      throw Error(draftErrors.access);
    const link=load(item);
    if(!matches(link,tab,item.turn)) {
      // A manually pasted reply may leave the link at the new-chat URL.
      // Never redirect an automatic transfer or a different tab.
      const sameTab=link.fresh && link.id===tab.id && link.origin===new URL(tab.url).origin;
      const chat=link.origin==="https://gemini.google.com" ? /^\/app\/[a-zA-Z0-9_-]+$/ : /^\/c\/[a-zA-Z0-9_-]+$/;
      if(!manualInsert || !item.continuation || !sameTab || !chat.test(path(tab.url)) ||
         !confirm("The linked tab now has a conversation address. Check that this is the same chat. Insert the current result here and update the link?"))
        throw Error("Return to the linked conversation or choose Unlink to switch chats.");
    }
    return tab;
  }
  return {active,load,remember,forget,matches};
})();

const replyStates = {
  changed:"Chat changed. Return to the linked tab.",
  generating:"Generating a response… Wait for the chat to finish.",
  waiting:"Send the draft in chat, then wait for a reply.",
  mismatch:"The last prompt doesn’t match this step. Check the chat and expand the prompt, or paste the reply manually.",
  unknown:"No completed answer found. Check the chat, then try again or paste manually.",
  ambiguous:"Copy only the requested tool block and paste it below for review.",
  incomplete:"The tool block looks incomplete. Wait or ask the chat to resend it.",
  large:"The reply is too long. Ask for smaller steps.",
  ready:"Reply available. Import it for review."
};

function replyStatus(state,elapsed) {
  return elapsed>=90000 && ["waiting","generating"].includes(state)
    ? "Still waiting. Check the chat for an error. Retry only the missing step and keep completed edits."
    : replyStates[state];
}
