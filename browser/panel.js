const el = id => document.getElementById(id);
const statusLine = msg => el("status").textContent = msg;
let port, pending, part, last, busy = false, done = false, shortcut = "";
chrome.commands.getAll().then(list => {
  shortcut = list.find(c => c.name === "copy-next")?.shortcut || "";
  draw();
});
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
  el("result").textContent = "";
}
let reviewed = null;
let progress = checkpoints.read(null);
function draw() {
  const saved = part?.total && progress.seen.size;
  el("recovery").hidden = !saved;
  el("resume").disabled = done;
  el("resume").textContent = saved === part?.total ? "View completion" : "Resume at "+(checkpoints.next(progress)+1);
  const relay = Boolean(part?.relay);
  const waiting = relay && !part.total;
  el("mode").textContent = relay ? "STUDY RELAY · OPENCODE" : "DOCUMENT QUEUE";
  el("relay").hidden = !relay || waiting;
  document.body.classList.toggle("relay",relay);
  for (const id of ["nav","seek","advance","bar"]) el(id).hidden = relay && part.total <= 1;
  if (!relay || waiting) resetReview(true);
  for (const id of ["copy","retry","advance","drag","back","jump","go"])
    el(id).disabled = busy || !part || waiting;
  el("connect").disabled = busy;
  if (waiting) {
    el("text").textContent = "";
    el("part").textContent = part.status;
    el("meta").textContent = "Start or continue your question in WebAgent.";
    el("copy").textContent = "Waiting for a prompt";
    return;
  }
  if (!part) {
    el("text").textContent = "";
    el("part").textContent = "Waiting for WebAgent";
    el("bar").value = 0;
    el("meta").textContent = "Enable sharing in Study relay or Copy in parts.";
    return;
  }
  const n = part.index + 1;
  el("part").textContent = done ? "Queue complete" : "Part "+n+" of "+part.total;
  if (relay && part.total === 1) el("part").textContent = part.status;
  el("bar").max = part.total;
  el("bar").value = progress.seen.size;
  el("meta").textContent = part.text.length.toLocaleString()+" UTF-16 units · "+(done?"Last part":"Ready to transfer");
  el("copy").textContent = "Copy next"+(shortcut?"  ·  "+shortcut:"");
  if (relay && part.total === 1) el("copy").textContent = (done ? "Copy again" : "Copy prompt") + (shortcut ? " · "+shortcut : "");
  if (progress.seen.has(part.index) && !done) el("copy").textContent = "Re-copy part "+n;
  if (part.total > 1) el("meta").textContent += " · "+progress.seen.size+" recorded";
  el("jump").max = part.total;
  el("jump").value = n;
  if(el("text").textContent !== part.text){
    el("text").textContent = part.text;
    el("text").scrollTop = 0;
  }
  el("retry").disabled = busy || last == null;
  el("back").disabled = busy || (!done && !part.index);
  for(const id of ["copy","drag","advance"]) el(id).disabled = busy || (done && !(relay && part.total === 1));
}
async function run(fn) {
  if (busy) return;
  busy = true;
  try { await fn(); }
  catch(e) {
    part = last = null;
    done = false;
    statusLine(e.message+" Click Connect to retry.");
  } finally { busy = false; draw(); }
}
async function get(i) {
  const result = await request(i);
  if(result.id !== part.id || result.turn !== part.turn) throw Error("Queue changed.");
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
  return run(async () => {
    const first = await request(0);
    if (first.total && !first.key) throw Error("Restart WebAgent to update the bridge.");
    if (part?.id === first.id && part.turn === first.turn) return statusLine("Still connected. Position kept.");
    resetReview(true);
    part = first;
    done = false;
    syncProgress();
    if (part.total && progress.seen.size) {
      await resume();
      const note = last == null ? "" : " Last copied: "+(last+1)+".";
      statusLine("Restored "+progress.seen.size+" of "+part.total+"."+note+" Check the chat before continuing.");
    } else statusLine(first.relay ? first.status : "Connected. Check the preview before copying.");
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
function transfer({retry=false, drag=false, deliberate=false} = {}) {
  if (!part?.total || (retry && last == null) || (done && !retry)) return;
  if (!busy) statusLine(drag ? "Recording drag…" : "Copying… Wait for confirmation.");
  return run(() => navigator.locks.request("webagent-transfer", async () => {
    const item = await get(retry ? last : part.index);
    syncProgress();
    const number = item.index + 1;
    if (progress.seen.has(item.index) && !deliberate) {
      statusLine("Duplicate blocked. Part "+number+" was already recorded. Use Re-copy or Resume.");
      return;
    }
    if (!drag && !writeClipboard(item.text)) {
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
    statusLine(drag ? "Recorded drag of part "+number+"." : "Copied "+number+" of "+item.total+". Paste and send it now.");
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
el("connect").onclick = connect;
el("copy").onclick = () => {
  if (done && part.total === 1) return transfer({retry:true, deliberate:true});
  return transfer({deliberate:progress.seen.has(part.index)});
};
el("retry").onclick = () => transfer({retry:true, deliberate:true});
el("back").onclick = () => show(part.index - (done?0:1));
el("go").onclick = () => show(Number(el("jump").value)-1);
el("drag").ondragstart = e => {
  if(!part?.total || busy || (done && part.total > 1)) return e.preventDefault();
  if (checkpoints.read(part).seen.has(part.index)) {
    statusLine("Duplicate drag blocked. Use Re-copy to retry.");
    return e.preventDefault();
  }
  e.dataTransfer.setData("text/plain",part.text);
  e.dataTransfer.effectAllowed="copy";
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
connect();

// Drop a revoked preview even when the browser is idle. Never read the clipboard.
setInterval(async () => {
  if(!part || busy || pending) return;
  try {
    const info = await request(null);
    if (busy) return;
    if(info.id !== part?.id) throw Error("Queue changed.");
    if (info.turn !== part.turn) await connect();
  } catch(e) {
    if (busy) return; // The pending copy checks the queue ID independently.
    part = last = null;
    done = false;
    statusLine(e.message+" Click Connect to retry.");
    draw();
  }
}, 650);

el("reply").oninput = () => resetReview();
async function respond(approve) {
  if (busy || !part?.relay || !part.total) return;
  const text = el("reply").value;
  if (approve && (!reviewed || reviewed.text !== text)) return resetReview();
  busy = true;
  el("reply").readOnly = true;
  el("review").disabled = el("approve").disabled = true;
  try {
    if (approve && reviewed.repeat && !confirm("This reply was already submitted during this session. Submit again?")) return;
    const result = await request(approve
      ? {turn:part.turn, action:"approve", token:reviewed.token, repeat:reviewed.repeat}
      : {turn:part.turn, action:"review", text});
    if (approve) {
      if (!result.accepted) throw Error("Reply was not accepted.");
      resetReview(true);
      part.total = 0;
      part.status = "Processing reply…";
      statusLine("Waiting for OpenCode…");
    } else {
      reviewed = {text, token:result.token, repeat:result.duplicate};
      el("result").textContent = result.tool
        ? result.tool+"\n"+JSON.stringify(result.args,null,2)
        : "Final answer · No tool call";
      el("approve").textContent = result.tool ? "Approve and run tool" : "Submit final answer";
      if (reviewed.repeat) el("result").textContent = "Repeated reply. Check the previous turn.\n"+el("result").textContent;
      el("approve").hidden = false;
    }
  } catch (e) {
    resetReview();
    el("result").textContent = e.message;
  } finally {
    busy = false;
    el("reply").readOnly = false;
    el("review").disabled = el("approve").disabled = false;
    draw();
  }
}
el("review").onclick = () => respond(false);
el("approve").onclick = () => respond(true);
