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
function draw() {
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
  el("bar").value = done ? n : n-1;
  el("meta").textContent = part.text.length.toLocaleString()+" UTF-16 units · "+(done?"Last part":"Ready to transfer");
  el("copy").textContent = "Copy next"+(shortcut?"  ·  "+shortcut:"");
  if (relay && part.total === 1) el("copy").textContent = (done ? "Copy again" : "Copy prompt") + (shortcut ? " · "+shortcut : "");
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
function connect() {
  return run(async () => {
    const first = await request(0);
    if (part?.id === first.id && part.turn === first.turn) return statusLine("Still connected. Position kept.");
    resetReview(true);
    part = first;
    done = false;
    last = null;
    statusLine(first.relay ? first.status : "Connected. Check the preview before copying.");
  });
}
async function advance() {
  if(part.index+1 === part.total) done = true;
  else part = await get(part.index+1);
}
function copy(retry=false) {
  if (!part?.total) return;
  if (part.relay && done && part.total === 1) retry = true;
  if(!part || (retry ? last == null : done)) return;
  return run(async () => {
    const item = await get(retry ? last : part.index);
    const field = document.createElement("textarea");
    field.value = item.text;
    field.style.cssText = "position:fixed;left:-9999px";
    document.body.append(field);
    field.select();
    let ok;
    try { ok = document.execCommand("copy"); }
    finally { field.remove(); }
    if(!ok) return statusLine("Copy failed. Focus this panel and try again.");
    last = item.index;
    statusLine("Copied "+(last+1)+" of "+item.total+". Paste and send it now.");
    if(!retry) await advance();
  });
}
function show(i) {
  if(!part || !Number.isInteger(i) || i<0 || i>=part.total) return;
  run(async()=>{part = await get(i); done = false; statusLine("Check the order before copying.");});
}
el("connect").onclick = connect;
el("copy").onclick = () => copy();
el("retry").onclick = () => copy(true);
el("back").onclick = () => show(part.index - (done?0:1));
el("go").onclick = () => show(Number(el("jump").value)-1);
el("drag").ondragstart = e => {
  if(!part?.total || busy || (done && part.total > 1)) return e.preventDefault();
  e.dataTransfer.setData("text/plain",part.text);
  e.dataTransfer.effectAllowed="copy";
};
el("advance").onclick = () => run(async()=>{await advance(); statusLine("Advanced without copying.");});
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
    const result = await request(approve
      ? {turn:part.turn, action:"approve", token:reviewed.token}
      : {turn:part.turn, action:"review", text});
    if (approve) {
      if (!result.accepted) throw Error("Reply was not accepted.");
      resetReview(true);
      part.total = 0;
      part.status = "Processing reply…";
      statusLine("Waiting for OpenCode…");
    } else {
      reviewed = {text, token:result.token};
      el("result").textContent = result.tool
        ? result.tool+"\n"+JSON.stringify(result.args,null,2)
        : "Final answer · No tool call";
      el("approve").textContent = result.tool ? "Approve and run tool" : "Submit final answer";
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
