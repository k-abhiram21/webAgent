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
    port.postMessage(index === null ? {ping:true} : {index});
  });
}
function draw() {
  for (const id of ["copy","retry","advance","drag","back","jump","go"])
    el(id).disabled = busy || !part;
  el("connect").disabled = busy;
  if (!part) {
    el("text").textContent = "";
    el("part").textContent = "Waiting for WebAgent";
    el("bar").value = 0;
    el("meta").textContent = "Share a message from Copy in parts.";
    return;
  }
  const n = part.index + 1;
  el("part").textContent = done ? "Queue complete" : "Part "+n+" of "+part.total;
  el("bar").max = part.total;
  el("bar").value = done ? n : n-1;
  el("meta").textContent = part.text.length.toLocaleString()+" UTF-16 units · "+(done?"Last part":"Ready to transfer");
  el("copy").textContent = "Copy next"+(shortcut?"  ·  "+shortcut:"");
  el("jump").max = part.total;
  el("jump").value = n;
  if(el("text").textContent !== part.text){
    el("text").textContent = part.text;
    el("text").scrollTop = 0;
  }
  el("retry").disabled = busy || last == null;
  el("back").disabled = busy || (!done && !part.index);
  for(const id of ["copy","drag","advance"]) el(id).disabled = busy || done;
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
  if(result.id !== part.id) throw Error("Queue changed.");
  return result;
}
function connect() {
  return run(async () => {
    const first = await request(0);
    if (part?.id === first.id) return statusLine("Still connected. Position kept.");
    part = first;
    done = false;
    last = null;
    statusLine("Connected. Check the preview before copying.");
  });
}
async function advance() {
  if(part.index+1 === part.total) done = true;
  else part = await get(part.index+1);
}
function copy(retry=false) {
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
  if(!part || busy || done) return e.preventDefault();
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
  if(e.ctrlKey && e.key==="Enter"){e.preventDefault();copy();}
});
connect();

// Drop a revoked preview even when the browser is idle. Never read the clipboard.
setInterval(async () => {
  if(!part || busy || pending) return;
  try {
    const info = await request(null);
    if(info.id !== part?.id) throw Error("Queue changed.");
  } catch(e) {
    if (busy) return; // The pending copy checks the queue ID independently.
    part = last = null;
    done = false;
    statusLine(e.message+" Click Connect to retry.");
    draw();
  }
}, 2000);
