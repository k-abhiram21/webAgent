const el = id => document.getElementById(id);
function statusLine(msg, tone = "") {
  el("status").className = tone || (/blocked|failed|already|check the chat|interrupted|retry\./i.test(msg) ? "warn" : "");
  el("status").textContent = msg;
}
function stage() {
  const step = grouping() || reviewed || el("result").textContent ? 2 : done || el("reply").value ? 1 : 0;
  if (part?.relay && part.total && (done || part.total === 1)) {
    el("part").textContent = reviewed
      ? (reviewed.tool ? "Review tool request" : reviewed.needsTool ? "Missing tool request" : part.summary ? "Review checkpoint" : "Review final answer")
      : el("result").textContent ? "Check your reply"
      : el("reply").value ? "Reply received"
      : done ? "Waiting for your reply" : part.status;
  }
  if (grouping() && !reviewed) el("part").textContent = "Review the next group";
  [...el("steps").children].forEach((item,i) => {
    item.className = i === step ? "current" : i < step ? "passed" : "";
    item.setAttribute("aria-current",i === step ? "step" : "false");
  });
  const size = el("reply").value.length;
  el("count").textContent = size ? size.toLocaleString()+" characters" : "";
  el("review").disabled = busy || !el("reply").value.trim();
  el("review").hidden = Boolean(reviewed);
  el("reply").setAttribute("aria-invalid",String(!reviewed && !!el("result").textContent));
  el("result").className = reviewed && !reviewed.repeat && !reviewed.needsTool ? "" : "warn";
}
let port, pending, part, last, busy = false, done = false, shortcut = "";
chrome.commands.getAll().then(list => {
  shortcut = list.find(c => c.name === "copy-next")?.shortcut || "";
  el("keys").textContent = (shortcut ? shortcut+" copies the next part in Brave. " : "")+"Ctrl+Enter copies inside the panel. Use Enter in Go to to jump." ;
  draw();
});
// This opt-in and the verified exchange exist only in this open panel.
let assist, inserted, imported, pendingDraft;
function resetPermission(){
  el("permission").value="manual";
}
function level(){
  const value=el("permission").value;
  return assisted(part) && ["read","write"].includes(value) ? value : "manual";
}
el("permission").onchange=()=>{
  if(level()==="manual") resetPermission();
  draw();
};
function approvalPolicy(){
  const current=level();
  return call=>{
    // Native review has already validated the project root and symlinks.
    const path=call.args?.path;
    if(typeof path!=="string" || !path.trim() || path.startsWith("~") ||
       path.startsWith("/") || path.includes("\\") || path.split("/").includes("..")) return false;
    if(call.tool==="read") return current!=="manual";
    return current==="write" && ["write","edit"].includes(call.tool);
  };
}
function stopAssist(){
  resetPermission();
  assist=inserted=imported=pendingDraft=undefined;
  el("automatic").checked=false;
}
function eligible(item){
  return item?.interactive && item.coding && item.session && item.relay;
}
const chatGPT="https://chatgpt.com";
const gemini="https://gemini.google.com";
let activeGemini=false, tabCheck=0;
function manualOnly(item){
  return activeGemini || (item?.relay && chatLink.load(item)?.origin===gemini);
}
// The tab hint controls the UI only. Recheck the actual destination before
// every transfer, including when activeTab access was granted after opening.
async function refreshProvider(){
  const check=++tabCheck;
  const [tab]=await chrome.tabs.query({active:true,currentWindow:true}).catch(()=>[]);
  if(check!==tabCheck) return;
  const next=tab?.url?.startsWith(gemini+"/") || false;
  if(next===activeGemini) return;
  activeGemini=next;
  if(next && assist){
    stopAssist();
    statusLine("Automatic transfers off. Use Insert and Import manually on Gemini.");
  }
  draw();
}
function assisted(item){
  return Boolean(assist && eligible(item) && !manualOnly(item) && item.id===assist.id && item.session===assist.session);
}
el("automatic").onchange=()=>{
  stopOrStart(el("automatic").checked);
};
function stopOrStart(enabled){
  stopAssist();
  if(enabled && eligible(part) && !manualOnly(part)){
    assist={id:part.id,session:part.session};
    el("automatic").checked=true;
    statusLine("Insert the prompt and send it. Keep the linked chat visible. Replies will appear here for approval.");
  } else statusLine("Automatic transfers off. Use Insert and Import manually.");
  draw();
}
let sequence = Promise.resolve();
function request(index) {
  const response = sequence.then(() => send(index));
  sequence = response.catch(()=>{});
  return response;
}
function send(index) {
  if (!port) {
    port = chrome.runtime.connectNative("org.webagent.queue");
    port.onMessage.addListener(value => {
      const handler = pending;
      pending = null;
      if (value.error) handler.reject(Error(value.error));
      else handler.resolve(value);
    });
    port.onDisconnect.addListener(() => {
      const message = chrome.runtime.lastError?.message || "Bridge disconnected.";
      port = null;
      pending?.reject(Error(message));
      pending = null;
      statusLine(message);
    });
  }
  return new Promise((resolve,reject) => {
    pending = {resolve,reject};
    port.postMessage(index === null ? {ping:true} : typeof index === "object" ? index : {index});
  });
}
function resetReview(clear = false) {
  if (clear) el("reply").value = "";
  reviewed = null;
  el("approve").hidden = true;
  el("repair").hidden = true;
  el("result").textContent = "";
}
let reviewed = null;
let progress = checkpoints.read(null);
function showReceipt() {
  const node = el("receipt");
  const message = part?.receipt || "";
  if (node.textContent !== message) node.textContent = message;
  node.hidden = !message;
  node.className = part?.failed ? "warn" : "";
}
let partialTurn;
function grouping() {
  return part?.total && part.remaining && partialTurn !== part.turn;
}
function draw() {
  // The native queue briefly has no session while OpenCode runs tools.
  if(!part || (assist && (part.id!==assist.id || (part.total && !assisted(part)) ||
      part.status==="Answer received" || part.status==="Request withdrawn"))) stopAssist();
  el("assist").hidden=!eligible(part) && !assist;
  const manual=manualOnly(part);
  el("readOptions").hidden=!assist || manual;
  el("permission").disabled=busy || !assisted(part);
  el("assistHelp").textContent=manual
    ? "Gemini · Manual mode. Click Insert into chat for each result. Use Import latest reply or paste the response here."
    : level()==="write" ? "All project files can reach ChatGPT before you send. OpenCode may ask before writes and edits. Commands require review."
    : level()==="read" ? "Any project file can appear in ChatGPT before you send. Writes, edits and commands require review."
    : "ChatGPT only. Review each tool request and press Send yourself. Approved results go into the linked draft.";
  el("automatic").disabled=manual || busy || (!assist && (done || !part?.total || !!el("reply").value || part.summary || part.total>1));
  showReceipt();
  drawChat();
  const saved = part?.total && progress.seen.size;
  el("recovery").hidden = !saved || (part.relay && part.total === 1);
  el("resume").disabled = done;
  el("resume").textContent = saved === part?.total ? "View completion" : "Resume at "+(checkpoints.next(progress)+1);
  const relay = Boolean(part?.relay);
  const mode = part?.coding ? "CODING RELAY" : "STUDY RELAY";
  const waiting = relay && !part.total;
  el("setup").hidden = !!part || busy;
  el("link").className = part ? "online" : "";
  el("link").textContent = part ? "Connected" : busy ? "Connecting" : "Offline";
  el("outgoing").hidden = !part?.total || !!grouping();
  el("partial").hidden = !grouping();
  el("partial").disabled = busy;
  el("steps").hidden = !relay || waiting;
  el("mode").textContent = !part ? "LOCAL BRIDGE" : relay ? mode+" · OPENCODE" : "DOCUMENT QUEUE";
  el("relay").hidden = !relay || waiting || (grouping() && !el("reply").value);
  document.body.classList.toggle("relay",relay);
  for (const id of ["nav","seek","advance","bar"]) el(id).hidden = relay && part.total <= 1;
  if (!relay || waiting) resetReview(true);
  el("switchChat").hidden = !part?.canSwitch;
  el("switchChat").disabled = busy || !!el("reply").value;
  el("expand").hidden = !part?.canExpand;
  el("expand").disabled = busy || !!el("reply").value || Boolean(progress.seen.size);
  el("expand").textContent = part?.summary
    ? (part.expanded ? "Use short request in the same chat" : "Show full checkpoint request")
    : part?.expanded ? "Use excerpts instead (omits some text)" : "Excerpts only · Restore full output";
  el("remaining").hidden = !grouping() || !!el("reply").value;
  el("remaining").textContent = "Review next group ("+(part?.remaining||0)+" left)";
  el("hint").hidden = !part?.interactive;
  el("hint").textContent = part?.summary ? "Import the summary or paste it here. Check that it includes your goal, recent changes and unfinished work." :
    grouping() ? "Check this group before sending it to OpenCode. You can send the combined results afterward." :
    assisted(part) && inserted?.turn===part?.turn ? (level()!=="manual" ? "Watching this turn. Your tool approval settings apply." : "Auto-import is watching this turn. Every tool needs your approval.") :
    assisted(part) && done && !el("reply").value ? "Manual import needed. Use Insert into chat for automatic matching on the next turn." :
    "Import or paste the reply to review it. Nothing runs until you confirm.";
  el("advance").hidden = true;
  for (const id of ["copy","retry","advance","drag","back","jump","go"])
    el(id).disabled = busy || !part || waiting;
  el("connect").disabled = busy;
  if (waiting) {
    el("text").textContent = "";
    el("part").textContent = part.status;
    if (part.interactive) {
      el("meta").textContent = "OpenCode terminal";
      statusLine(part.status === "Answer received" ? "Turn complete. Ask a follow-up in OpenCode." :
        part.status.startsWith("Summary submitted") ? "Keep OpenCode open. If you ran /compact yourself, type your next task there." :
        part.status === "Ready" ? "Type your task in OpenCode." : "Check the terminal for permissions, progress and results.");
      return;
    }
    if (part.status === "Answer received") {
      el("meta").textContent = "Turn complete";
      statusLine("Nothing left to send. Start a follow-up in WebAgent whenever you’re ready.");
      return;
    }
    const processing = /Starting|Processing|Running|Submitting/.test(part.status);
    el("meta").textContent = processing ? "Keep WebAgent open." : "Continue in the Relay tab.";
    statusLine(part.status === "Confirm on desktop" ? "Review and confirm the request in WebAgent." : processing ? "Waiting for OpenCode…" : /Interrupted|failed|withdrawn|Could not/.test(part.status) ? "Check WebAgent for details before retrying." : "Ask a question in WebAgent to begin.", processing ? "working" : part.status === "Ready" ? "" : "warn");
    el("copy").textContent = "Waiting for a prompt";
    return;
  }
  if (!part) {
    el("text").textContent = "";
    el("copy").textContent = "Copy next";
    el("part").textContent = busy ? "Connecting…" : "Waiting for WebAgent";
    el("bar").value = 0;
    el("meta").textContent = "";
    return;
  }
  const n = part.index + 1;
  el("part").textContent = done ? (relay ? "Waiting for your reply" : "Queue complete") : "Part "+n+" of "+part.total;
  if (relay && part.total === 1) el("part").textContent = part.status;
  if (relay && part.total > 1) el("mode").textContent = mode+" · "+part.status;
  el("drag").disabled = busy || progress.seen.has(part.index);
  el("insert").disabled = busy || done || progress.seen.has(part.index) ||
    Boolean(inserted?.pending && inserted.turn===part.turn);
  el("insert").textContent = part.total === 1 ? (part.summary ? "Insert summary request" : "Insert into chat") : "Insert part "+n+" into chat";
  el("bar").max = part.total;
  el("bar").value = progress.seen.size;
  el("meta").textContent = part.text.length.toLocaleString()+" characters"+(done?" · Recorded":"");
  if (part.session) el("meta").textContent += " · Session …"+part.session.slice(-6);
  el("meta").title = part.budget ? part.budget.toLocaleString()+" token budget" : "";
  el("copy").textContent = "Copy next"+(shortcut?"  ·  "+shortcut:"");
  if (relay && part.total === 1) el("copy").textContent = "Copy prompt" + (shortcut ? " · "+shortcut : "");
  if (done && relay && part.total === 1) el("copy").textContent = "Re-copy prompt";
  if (progress.seen.has(part.index) && !done) el("copy").textContent = "Re-copy part "+n;
  if (part.total > 1) el("meta").textContent += " · "+progress.seen.size+" recorded";
  stage();
  el("jump").max = part.total;
  el("jump").value = n;
  if(el("text").textContent !== part.text){
    el("text").textContent = part.text;
    el("text").scrollTop = 0;
  }
  el("retry").disabled = busy || last == null;
  el("back").disabled = busy || (!done && !part.index);
  for(const id of ["copy","advance"]) el(id).disabled = busy || (done && !(relay && part.total === 1));
}
async function run(fn) {
  if (busy) return;
  busy = true;
  el("connect").disabled = true;
  try { await fn(); }
  catch(e) {
    part = last = null;
    done = false;
    statusLine(e.message+" Click Connect to retry.");
  } finally { busy = false; draw(); }
}
async function get(i) {
  const result = await request(i);
  if(result.id !== part.id || result.turn !== part.turn || result.key !== part.key) throw Error("Queue changed.");
  return result;
}
function syncProgress() {
  progress = checkpoints.read(part);
  last = progress.last;
}
async function resume() {
  syncProgress();
  const index = checkpoints.next(progress);
  done = index === part.total;
  const target = done ? part.total-1 : index;
  if (part.index !== target) part = await get(target);
}
function connect() {
  refreshProvider();
  return run(async () => {
    statusLine("Checking desktop connection…","working");
    const first = await request(0);
    if (first.total && !first.key) throw Error("Restart WebAgent to update the bridge.");
    if (part?.id === first.id && part.turn === first.turn && part.key === first.key) return statusLine("Still connected. Position kept.");
    resetReview(true);
    part = first;
    // A resumed session may still point at yesterday's conversation.
    // Preserve reloads of the same turn, including multipart transfers.
    if (eligible(first) && first.total && !first.continuation && !first.summary &&
        /fresh/i.test(first.status) && chatLink.load(first)?.turn!==first.turn) {
      chatLink.forget(first);
      stopAssist();
    }
    done = false;
    syncProgress();
    if (part.total && progress.seen.size) {
      await resume();
      const note = last == null ? "" : " Last transfer: "+(last+1)+".";
      statusLine("Restored "+progress.seen.size+" of "+part.total+"."+note+" Check the chat before continuing.");
    } else if (first.remaining) {
      statusLine("The previous group finished. Review the next group or share only the results so far.");
    } else if (first.summary) {
      statusLine(first.continuation
        ? "OpenCode needs a summary to keep working. Send this in the same chat, then import the summary. No tools run here."
        : "History changed. Unlink the old tab if shown, then send the supplied context in a fresh chat and import the summary.");
    } else if (first.checkpoint && !first.continuation) {
      statusLine("Summary saved. Open a new chat and send this prompt to continue the task.");
    } else if(first.interactive && (!first.receipt || /fresh/i.test(first.status))) {
      statusLine(/fresh/i.test(first.status) ? "Open a new ChatGPT or Gemini chat. Insert the prompt, send it there, then import the reply below." : "Send this update in the same chat, then import the reply below.");
    } else if (first.relay && first.receipt) {
      statusLine(first.total>1
        ? "Send each part in the same chat. Import the reply only after the last part."
        : "Send the tool result to the same chat, then import the next reply.");
    } else statusLine(first.relay ? "Insert or copy the prompt, then send it in your web chat." : "Copy each part into the same chat, in order.");
  });
}
function writeClipboard(text) {
  const field = document.createElement("textarea");
  field.value = text;
  field.style.cssText = "position:fixed;left:-9999px";
  document.body.append(field);
  field.select();
  try { return document.execCommand("copy"); }
  finally { field.remove(); }
}
function transfer({retry=false, drag=false, insert=false, deliberate=false, automatic} = {}) {
  if (grouping()) return statusLine("Review the next group or choose Use current results only.");
  if (!part?.total || (retry && last == null) || (done && !retry && !deliberate)) return;
  if (!busy) statusLine(insert ? "Inserting into chat…" : drag ? "Recording drag…" : "Copying… Wait for confirmation.", "working");
  return run(() => navigator.locks.request("webagent-transfer", async () => {
    const item = await get(retry ? last : part.index);
    if (!insert || !assisted(item)) inserted=undefined;
    syncProgress();
    const number = item.index + 1;
    if (progress.seen.has(item.index) && !deliberate) {
      statusLine("Duplicate blocked. Part "+number+" was already recorded. Use Re-copy or Resume.");
      return;
    }
    if (insert) {
      let target;
      if (item.relay) {
        try { target=await chatLink.active(item,!automatic); }
        catch(e) { return statusLine(e.message,"warn"); }
      }
      if(target && new URL(target.url).origin!==chatGPT){
        stopAssist();
        if(automatic) return statusLine("Automatic drafting is only available on ChatGPT.","warn");
      }
      if(automatic && (!assist || automatic!==assist || !assisted(item) || document.hidden ||
          el("reply").value || !target || target.id!==automatic.tab || target.url!==automatic.url))
        return statusLine("Automatic draft paused. Check the linked chat and insert manually.","warn");
      // A visible, per-turn marker prevents a previous identical prompt from matching.
      const tagged=item.text+"\n\n[WebAgent turn "+crypto.randomUUID().slice(0,12)+"]";
      const track=target && new URL(target.url).origin===chatGPT && assisted(item) && item.total===1 && !item.summary && tagged.length<=9800;
      const result = await insertDraft(track ? tagged : item.text,target);
      if (target && track && assisted(item) && (result==="ok" || result==="check")) {
        // The editor can re-render before verification. Never write a second
        // time. Only the complete sent prompt with its marker can confirm it.
        inserted={turn:item.turn,text:tagged,pending:result==="check"};
        chatLink.remember(item,target);
        if (inserted.pending) return statusLine(
          "Check the draft. If complete, send it once. Watching for the marked message. If empty, turn automatic transfers off and on to retry.","warn");
      } else if (result==="ok" && target) chatLink.remember(item,target);
      if (result !== "ok") return statusLine(draftErrors[result] || draftErrors.check, "warn");
    } else if (!drag && !writeClipboard(item.text)) {
      statusLine("Copy failed. Focus this panel and try again.");
      return;
    }
    if (retry || progress.seen.has(item.index)) {
      statusLine("Re-copied part "+number+". Progress unchanged.");
      return;
    }
    if (!drag) progress.last = item.index;
    progress.seen.add(item.index);
    checkpoints.save(part, progress);
    statusLine(item.relay && item.total>1 && number<item.total
      ? (insert ? "Draft inserted. " : drag ? "Drag recorded. " : "Paste this part. ")+"Send part "+number+" now. Wait for acknowledgment, then send the next part. Import only after the last part."
      : inserted?.turn && inserted.turn===item.turn && insert ? "Draft ready. Review it and press Send in chat. The reply will appear here automatically."
      : insert ? "Inserted "+number+" of "+item.total+". Check the draft and press Enter to send."
      : drag ? "Recorded drag of part "+number+"."
      : item.relay && item.total === 1
        ? "Prompt copied. Send it in chat, then import the reply below."
        : "Copied "+number+" of "+item.total+". Paste and send it now.");
    await resume();
  }));
}
function copy() {
  if (done) return statusLine("Queue complete. Use Re-copy for an intentional retry.");
  return transfer();
}
function show(i) {
  if(!part || !Number.isInteger(i) || i<0 || i>=part.total) return;
  run(async()=>{
    part = await get(i);
    done = false;
    syncProgress();
    statusLine(progress.seen.has(i) ? "Already recorded. Re-copy only if needed." : "After transfer, the queue returns to the first missing part.");
  });
}
el("resume").onclick = () => run(async () => {
  await resume();
  statusLine(done ? "All parts recorded. Check delivery in chat." : "First unrecorded part selected.");
});
el("restart").onclick = () => {
  if (!confirm("Clear this queue’s progress and start from part 1?")) return;
  run(() => navigator.locks.request("webagent-transfer", async () => {
    part = await get(0);
    checkpoints.clear(part);
    syncProgress();
    done = false;
    statusLine("Progress cleared. Start in a fresh chat.");
  }));
};
el("connect").onclick = el("reconnect").onclick = connect;
el("jump").onkeydown = event => {
  if (event.key === "Enter" && !event.ctrlKey) el("go").click();
};
el("insert").onclick = () => transfer({insert:true});
el("copy").onclick = () => {
  if (done && part.total === 1) return transfer({deliberate:true});
  return transfer({deliberate:progress.seen.has(part.index)});
};
el("retry").onclick = () => transfer({retry:true, deliberate:true});
el("back").onclick = () => show(part.index - (done?0:1));
el("go").onclick = () => show(Number(el("jump").value)-1);
el("drag").onclick = () => statusLine("Hold and drag this button onto your chat input.");
el("drag").ondragstart = e => {
  if(!part?.total || busy || (done && part.total > 1)) return e.preventDefault();
  if (checkpoints.read(part).seen.has(part.index)) {
    statusLine("Duplicate drag blocked. Use Re-copy to retry.");
    return e.preventDefault();
  }
  e.dataTransfer.setData("text/plain",part.text);
  e.dataTransfer.effectAllowed="copy";
};
el("drag").ondragend = () => {
  if (part?.total && !done) {
    el("advance").hidden = false;
    statusLine("Check the chat input. Mark the drag only if the text arrived.");
  }
};
el("advance").onclick = () => transfer({drag:true});
chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (!msg.copy || sender.id !== chrome.runtime.id) return;
  chrome.windows.getCurrent().then(async win => {
    if (!win.focused) return;
    const tab = await chrome.tabs.getCurrent();
    if (tab && !tab.active) return;
    await copy();
    reply(el("status").textContent);
  });
  return true;
});
document.addEventListener("keydown",e=>{
  if(e.target !== el("reply") && e.ctrlKey && e.key==="Enter"){e.preventDefault();copy();}
});
let checking=false, watchTurn, since;
chrome.tabs.onActivated?.addListener(refreshProvider);
chrome.tabs.onUpdated?.addListener((id,change,tab)=>{
  if(tab.active && (change.url || change.status==="complete")) refreshProvider();
});
connect();

// Drop a revoked preview even when the browser is idle. Never read the clipboard.
setInterval(async () => {
  if(!part || busy || pending) return;
  try {
    const info = await request(null);
    if (busy) return;
    if(info.id !== part?.id) throw Error("Queue changed.");
    if (info.turn !== part.turn) await connect();
    else if (part.relay && part.total && info.expanded!==part.expanded) {
      part=null;
      await connect();
    }
    else if (part.relay) {
      part.receipt = info.receipt;
      part.failed = info.failed;
      showReceipt();
    }
    if(pendingDraft) await draftResults();
  } catch(e) {
    if (busy) return; // The pending copy checks the queue ID independently.
    const finished = part?.interactive && part.status==="Answer received";
    part = last = null;
    done = false;
    statusLine(finished
      ? "Turn complete. Send another task in OpenCode, then click Connect."
      : e.message+" Click Connect to retry.");
    draw();
  }
}, 650);

el("reply").oninput = event => {
  imported=inserted=undefined;
  el("switchChat").disabled = busy || !!event.target.value;
  el("expand").disabled = busy || !!event.target.value || Boolean(progress.seen.size);
  drawChat();
  el("remaining").hidden = !grouping() || !!event.target.value;
  resetReview();
  stage();
  if (event.inputType === "insertFromPaste" && el("reply").value.trim()) {
    if (el("reply").value.length >= el("reply").maxLength) {
      return statusLine("Reply at size limit. Check for truncation before reviewing.", "warn");
    }
    return respond(false);
  }
  statusLine(el("reply").value.trim() ? "Reply entered. Review before submitting." : "Paste the response from your chat.");
};
// A request for tool output may also be a genuine clarification. Never
// infer a call from prose or prevent a deliberate plain-text submission.
function asksForOutput(text) {
  return /^(?:please\s+|(?:can|could|would) you (?:please )?)?(?:paste|provide|send|share|give me)\b[^.!?\n]{0,80}\b(?:results?|output|contents?)\b/i.test(text.trim());
}
async function respond(approve) {
  if (busy || !part?.relay || !part.total) return;
  const text = el("reply").value;
  if (approve && (!reviewed || reviewed.text !== text)) return resetReview();
  busy = true;
  el("reply").readOnly = true;
  el("review").disabled = el("approve").disabled = true;
  try {
    if (approve && reviewed.needsTool &&
        !confirm("This sends only the text and ends this turn. No tool will run. Continue?")) return;
    if (approve && reviewed.repeat && !confirm("This reply was already submitted during this session. Submit again?")) return;
    statusLine(approve ? "Submitting to WebAgent…" : "Checking reply…","working");
    const result = await request(approve
      ? {turn:part.turn, action:"approve", token:reviewed.token, repeat:reviewed.repeat}
      : {turn:part.turn, action:"review", text});
    if (approve) {
      if (!result.accepted) throw Error("Reply was not accepted.");
      if (assisted(part) && reviewed.tool && !reviewed.repeat && imported?.turn===part.turn &&
          imported.text===text && !part.summary) pendingDraft=imported;
      else pendingDraft=undefined;
      imported=inserted=undefined;
      if (!reviewed.tool) stopAssist();
      if (part.summary) {
        // Only release the old tab after OpenCode's bridge accepted the checkpoint.
        chatLink.forget(part);
      }
      resetReview(true);
      part.total = 0;
      part.status = "Processing reply…";
      statusLine(part.summary ? "Summary submitted. Open a new chat for the next prompt." : "Waiting for OpenCode…");
    } else {
      statusLine(part.summary ? "Review the summary. Submitting it unlinks the old chat so you can continue in a new one."
        : result.tool ? "Check the tool and arguments below before approving." : "Review the answer, then submit it to OpenCode.");
      reviewed = {text, token:result.token, repeat:result.duplicate, tool:result.tool,
        args:result.args, normalized:result.normalized};
      el("result").textContent = result.tool
        ? result.tool+"\n"+JSON.stringify(result.args,null,2)
        : part.summary ? "Check the summary before continuing in a fresh chat." : "Final answer · Submit to finish this turn.";
      el("approve").textContent = part.summary ? "Submit checkpoint" : part.interactive && result.tool ? "Send to OpenCode" : ["batch","write","edit","shell"].includes(result.tool) ? "Review on desktop" : result.tool ? "Approve and run tool" : "Submit final answer";
      if(result.tool==="batch") {
        const summary=result.args.map(({tool,args},i)=>(i+1)+". "+tool+" · "+(args.path||args.pattern||"")).join("\n");
        const groups=result.args.length>10;
        if(groups) el("approve").textContent="Send first 10 to OpenCode";
        el("result").textContent=(groups?"Only the first 10 run now. Review the rest after this group.":result.args.length+" independent requests")+"\n"+summary+"\n\n"+JSON.stringify(result.args,null,2);
      }
      if (result.normalized) el("result").textContent="Copied line breaks or tabs were preserved. Check the exact arguments.\n"+el("result").textContent;
      if(part.interactive && result.tool) {
        const calls=result.tool==="batch"?result.args:[result];
        const changes=calls.some(c=>["write","edit","shell"].includes(c.tool));
        statusLine(changes?"Review the request below, then check each permission in OpenCode. Choose Allow once or Reject.":"These searches and reads run as soon as you send them to OpenCode. Check the paths first.");
      }
      if (part.interactive && part.coding && !part.summary && !result.tool && asksForOutput(text)) {
        reviewed.needsTool=true;
        statusLine("The chat appears to be waiting for a result. No tool was requested.","warn");
        el("result").textContent="Copy the correction below and send it in the same chat. Replace this reply with the new XML block, then review it.";
        el("repair").hidden=false;
        el("approve").textContent="Finish with text anyway";
      }
      if (reviewed.repeat) el("result").textContent = "Repeated reply. Check the previous turn.\n"+el("result").textContent;
      el("approve").hidden = false;
    }
  } catch (e) {
    resetReview();
    statusLine("Review failed. Check the details below.","warn");
    el("result").textContent = e.message;
    el("repair").hidden = !part?.interactive || approve;
  } finally {
    busy = false;
    el("reply").readOnly = false;
    el("review").disabled = el("approve").disabled = false;
    draw();
    if (reviewed || el("result").textContent) (reviewed ? el("approve") : el("result")).scrollIntoView({block:"nearest"});
  }
}
el("review").onclick = () => respond(false);
el("approve").onclick = () => respond(true);


el("switchChat").onclick = () => {
  if (busy || !part?.canSwitch || el("reply").value) return;
  if (!confirm("Prepare this session for a new chat? The preview may include private code, previous messages and tool results. Check it before sending. Automatic transfers will turn off.")) return;
  return run(async()=>{
    stopAssist();
    const old=part;
    const result=await request({turn:old.turn,action:"switch"});
    if(!result.switched) throw Error("Switch unavailable. Update the relay.");
    chatLink.forget(old);
    resetReview(true);
    part=await request(0);
    done=false;
    syncProgress();
    statusLine("Open a fresh chat in ChatGPT or Gemini. Review the context below and send it in order.");
  });
};
el("expand").onclick = () => run(async()=>{
  inserted=undefined;
  part = await request({turn:part.turn,action:"expand"});
  done=false;
  syncProgress();
  if(progress.seen.size) await resume();
  statusLine(part.summary
    ? (part.expanded ? "Full history selected. Check it for private data and send only this version." : "Use this shorter request in the same conversation.")
    : "Check the preview. Send just one version of these results.");
});
el("partial").onclick = ()=>{
  if (busy || !grouping()) return;
  partialTurn=part.turn;
  resetReview(true);
  draw();
  statusLine("Send these results to the same chat. The remaining requests will be discarded when you submit a new reply.");
};
el("remaining").onclick = async()=>{
  if(busy || el("reply").value) return;
  const turn=part.turn;
  try {
    const data=await request({turn,action:"remaining"});
    if(part?.turn!==turn || el("reply").value) return;
    el("reply").value=data.text;
    await respond(false);
  } catch(e){statusLine(e.message,"warn");}
};
el("repair").onclick = ()=>{
  const correction = reviewed?.needsTool ?
    "Your last response asked for output without a tool call. Request the missing operation now in one fenced XML block using the original OpenCode protocol. Do not repeat completed operations. Wait for the actual result." :
    part.summary ? "Return only the requested Markdown summary with the ## Objective heading. No tool calls." :
    "The reply could not be submitted. Resend only the complete XML code block with valid JSON, escaped newlines and quotes. Use project-relative paths, one change per file and at most ten independent calls. Run shell separately. Do not repeat any earlier successful actions.";
  statusLine(writeClipboard(correction)?"Paste this request into the same chat. Replace the old reply below with its correction.":"Copy failed. Check panel focus and try again.");
};

function drawChat() {
  const enabled=part?.relay && part.total && !grouping();
  const link=enabled && chatLink.load(part);
  el("binding").hidden=!link;
  el("provider").textContent=link ? (link.origin==="https://chatgpt.com"?"ChatGPT":"Gemini")+" tab linked" : "";
  el("unlink").disabled=busy;
  el("import").hidden=!enabled || !!el("reply").value;
  el("import").disabled=busy || Boolean(part?.total>1 && !done);
  el("import").textContent=part?.summary ? "Import summary" :
    assisted(part) && inserted?.turn===part?.turn ? "Check now" : "Import latest reply";
  if(watchTurn!==part?.turn || !enabled || el("reply").value) {
    watchTurn=part?.turn;
    since=Date.now();
    el("watch").hidden=true;
  }
}

el("unlink").onclick=()=>{
  if(busy || !part) return;
  stopAssist();
  chatLink.forget(part);
  el("watch").hidden=true;
  draw();
  statusLine("Tab unlinked. Check the active conversation before inserting or importing.");
};

// A result must follow an approved, matched reply. Never insert on connect,
// after a reload, into a new chat, or on a different OpenCode session.
async function draftResults(){
  if(!pendingDraft || !part?.total || busy || document.hidden) return;
  const previous=pendingDraft, item=part, mode=assist;
  if(!(await chrome.windows.getCurrent()).focused || pendingDraft!==previous || item!==part) return;
  pendingDraft=undefined;
  if(!assisted(item) || item.turn===previous.turn || !item.continuation ||
     !item.receipt || item.failed || item.summary || item.remaining || item.total!==1 ||
     done || busy || document.hidden || el("reply").value) return;
  try {
    const tab=await chatLink.active(item);
    if(new URL(tab.url).origin!==chatGPT || tab.id!==previous.tab || tab.url!==previous.url || chatLink.load(item)?.turn!==previous.turn)
      throw Error("changed");
    const [frame]=await chrome.scripting.executeScript({
      target:{tabId:tab.id},func:inspectChat,args:[tab.url,previous.prompt,true,false,true]
    });
    if(item!==part || busy || done || assist!==mode || el("reply").value) return;
    if(frame?.result?.state!=="ready" || frame.result.text!==previous.text ||
       !(await chrome.windows.getCurrent()).focused) throw Error("changed");
    if(item!==part || busy || done || assist!==mode) return;
    mode.tab=previous.tab;
    mode.url=previous.url;
    await transfer({insert:true,automatic:mode});
  } catch {
    if(item===part) statusLine("Draft paused. Return to the linked chat and insert the results manually.","warn");
  }
}

async function checkChat(collect) {
  if(checking || busy || !part?.relay || !part.total || grouping() || el("reply").value) return;
  const item=part;
  const link=chatLink.load(item);
  if(!collect && link?.origin!==chatGPT) return;
  const mode=assist;
  // A click while watching is a request to check now. Preserve the same
  // marker verification and result-drafting chain as a scheduled check.
  const automatic=assisted(item) && inserted?.turn===item.turn;
  const attempt=automatic ? inserted : null;
  const permitted=approvalPolicy();
  if(!collect && ((!done && !attempt?.pending) || link?.turn!==item.turn || document.hidden)) return;
  const expected=attempt?.text ?? item.text;
  checking=true;
  const valid=()=>part===item && !busy && !el("reply").value &&
    (!automatic || (mode===assist && inserted===attempt && !document.hidden)) &&
    JSON.stringify(chatLink.load(item))===JSON.stringify(link);
  const show=message=>{
    if(!valid()) return;
    el("watch").hidden=false;
    el("watch").textContent=message;
  };
  try {
    if(automatic && !(await chrome.windows.getCurrent()).focused)
      return show("Auto-import paused. Bring the linked Brave window to the front.");
    if(collect) show("Checking the latest reply…");
    const tab=await chatLink.active(item);
    if(!valid() || ((!collect || automatic) && new URL(tab.url).origin!==chatGPT)) return;
    const inspect=async (prompt,strict)=>(await chrome.scripting.executeScript({
      target:{tabId:tab.id},func:inspectChat,args:[tab.url,prompt,collect || automatic,Boolean(item.summary),strict]
    }))[0]?.result;
    let result=await inspect(expected,automatic);
    let verified=automatic;
    if(collect && automatic && result?.state==="mismatch" && valid()){
      // Manual recovery can import for review, but never draft from a loose match.
      verified=false;
      result=await inspect(item.text,false);
    }
    const current=await chatLink.active(item);
    if(!valid() || current.id!==tab.id || current.url!==tab.url) return;
    if(!result) throw Error(draftErrors.access);
    if(automatic && result.state!=="ready")
      show("Auto-import · "+replyStatus(result.state,Date.now()-since));
    else show(replyStatus(result.state,Date.now()-since));
    if((!collect && !automatic) || result.state!=="ready" || !result.text) return;
    if(result.text.length>el("reply").maxLength) return show(replyStates.large);
    if(automatic && (!(await chrome.windows.getCurrent()).focused || !valid())) return;
    if(automatic){
      const live=await request(null);
      if(live.id!==item.id || live.turn!==item.turn)
        return show("The OpenCode turn changed. Check the current prompt.");
    }
    if(!valid()) return;
    chatLink.remember(item,current);
    if(verified && attempt.pending) {
      progress.seen.add(item.index);
      progress.last=last=item.index;
      checkpoints.save(item,progress);
      done=true;
    }
    imported=verified ? {turn:item.turn,prompt:expected,text:result.text,tab:current.id,url:current.url} : undefined;
    inserted=undefined;
    resetReview();
    el("reply").value=result.text;
    el("expand").disabled=true;
    drawChat();
    stage();
    await respond(false);
    // Only act on the exact reply that the native parser just validated.
    // Manual pastes, corrections, duplicate calls and mixed batches stop here.
    const review=reviewed;
    if(verified && review?.tool && !review.repeat && !review.normalized && !item.failed &&
        imported?.text===review.text && !item.summary && !item.remaining){
      const calls=review.tool==="batch" ? review.args : [review];
      if(calls.length && calls.length<=10 && calls.every(permitted)){
        const active=await chatLink.active(item);
        const focused=(await chrome.windows.getCurrent()).focused;
        const stillPermitted=approvalPolicy();
        if(focused && !document.hidden && !busy && part===item && mode===assist && reviewed===review &&
            imported?.text===review.text && active.id===current.id && active.url===current.url &&
            calls.every(stillPermitted)){
          await respond(true);
          return;
        }
      }
    }
    if(verified && reviewed && !reviewed.needsTool) statusLine((collect ? "Reply matched. " : "Imported automatically. ")+el("status").textContent);
  } catch(e) {
    show(e.message.includes("linked conversation") ? e.message : draftErrors.access);
  } finally { checking=false; }
}
el("import").onclick=()=>checkChat(true);
// Keep the slower status-only cadence outside an opted-in transfer.
let lastPassiveCheck=0;
setInterval(()=>{
  if(!assist && Date.now()-lastPassiveCheck<2500) return;
  lastPassiveCheck=Date.now();
  return checkChat(false);
},750);
