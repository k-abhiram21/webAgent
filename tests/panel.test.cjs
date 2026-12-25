const test=require("node:test");
const assert=require("node:assert/strict");
const vm=require("node:vm");
const fs=require("node:fs");

// Run the actual side panel handlers against an in-memory native port.
function panel(item) {
  const elements={};
  const node=id=>elements[id]??={value:"",textContent:"",children:[],setAttribute(){},scrollIntoView(){}};
  let receive,clock,watch;
  const calls=[],drafts=[];
  const tab={id:4,url:"https://chatgpt.com/c/test"};
  const state={inspections:0,focused:true,reply:{state:"ready",text:'<opencode:tool name="read">{"path":"a"}</opencode:tool>'}};
  const scripting={executeScript:async({func,args})=>{
    if(func.name==="fillChatDraft"){drafts.push(args[0]);return [{result:state.insertResult??"ok"}];}
    state.inspections++;return [{result:state.reply}];
  }};
  const data=new Map();
  const port={
    onMessage:{addListener:fn=>receive=fn},onDisconnect:{addListener(){}},
    postMessage(req){
      if(req.action) calls.push(req.action);
      if(req.action==="switch"){
        Object.assign(item,{turn:"new",key:"new",canSwitch:false,text:"full history",switched:true});
      }
      const response=req.action==="review"?{token:"t",tool:item.tool,args:{path:"a"},...state.review}:
        req.action==="approve"?{accepted:true}:{...item,index:req.index??0};
      queueMicrotask(()=>receive(response));
    }
  };
  const ctx=vm.createContext({
    confirm:()=>true,crypto:require("node:crypto"),URL,navigator:{locks:{request:async(name,fn)=>fn()}},
    chrome:{windows:{getCurrent:async()=>({focused:state.focused})},tabs:{query:async()=>[tab]},scripting,commands:{getAll:async()=>[]},runtime:{connectNative:()=>port,onMessage:{addListener(){}}}},
    document:{getElementById:node,body:{classList:{toggle(){}}},addEventListener(){}},
    setInterval(fn,n){if(n===650)clock=fn;else watch=fn;},
    localStorage:{getItem:k=>data.get(k),setItem:(k,v)=>data.set(k,v),removeItem:k=>data.delete(k)}
  });
  for(const file of ["progress","draft","reply","panel"])
    vm.runInContext(fs.readFileSync(require.resolve("../browser/"+file+".js"),"utf8"),ctx);
  return {node,data,tick:()=>clock(),watch:()=>watch(),tab,calls,drafts,state};
}

test("checkpoint review preserves the link until approved, then guides the fresh start",async()=>{
  const item={id:"one",session:"ses_A",key:"k",turn:"t",summary:true,continuation:true,canExpand:true,
    total:1,relay:true,interactive:true,status:"Summarize",text:"request"};
  const {node,data,tick}=panel(item);
  await new Promise(setImmediate);
  assert.match(node("status").textContent,/same chat/);
  assert.equal(node("insert").textContent,"Insert summary request");
  assert.equal(node("import").textContent,"Import summary");
  data.set("webagent.chat.ses_A","{}");
  node("reply").value="## Objective\nTest";
  await node("review").onclick();
  assert.equal(node("approve").textContent,"Submit checkpoint");
  assert.equal(data.size,1);
  await node("approve").onclick();
  assert.equal(data.size,0);
  Object.assign(item,{key:"next",turn:"t2",summary:false,continuation:false,checkpoint:true,status:"Checkpoint"});
  await tick();
  assert.match(node("status").textContent,/new chat/);
});

test("multipart relay explains the order before allowing import",async()=>{
  const {node}=panel({id:"one",key:"k",turn:"t",relay:true,interactive:true,total:2,
    receipt:"Read succeeded",text:"first",status:"Continue same chat"});
  await new Promise(setImmediate);
  assert.equal(node("import").disabled,true);
  assert.match(node("status").textContent,/last part/);
  assert.equal(node("insert").textContent,"Insert part 1 into chat");
});

async function startTransfer(tool="read",result="ok"){
  const item={id:"queue",session:"ses_test",key:"initial",turn:"one",total:1,
    relay:true,interactive:true,coding:true,status:"Start in fresh chat",text:"request",tool};
  const p=panel(item);
  await new Promise(setImmediate);
  p.state.insertResult=result;
  p.node("automatic").checked=true;
  p.node("automatic").onchange();
  await p.node("insert").onclick();
  assert.match(p.drafts[0],/request.*WebAgent turn/s);
  return {...p,item};
}
function results(item) {
  Object.assign(item,{turn:"two",key:"next",text:"result",receipt:"1 succeeded",
    continuation:true,status:"Send results to the same chat"});
}
for(const tool of ["read","edit","write","shell"])test(tool+" imports for review and drafts once only after approval",async()=>{
  const {item,node,calls,tick,watch,drafts,state}=await startTransfer(tool);
  state.reply.text='<opencode:tool name="'+tool+'">{"path":"a"}</opencode:tool>';
  await watch();
  await watch();
  assert.deepEqual(calls,["review"]);
  assert.equal(node("approve").hidden,false);
  await node("approve").onclick();
  assert.deepEqual(calls,["review","approve"]);
  Object.assign(item,{total:0,turn:"waiting",session:undefined,status:"Check OpenCode"});
  await tick();
  Object.assign(item,{total:1,session:"ses_test"});
  results(item);
  state.focused=false;
  await tick();
  assert.equal(drafts.length,1);
  state.focused=true;
  await tick();
  await tick();
  assert.equal(drafts.length,2);
  assert.match(drafts[1],/^result/);
  item.tool=undefined;
  state.reply.text="Done.";
  await watch();
  assert.equal(node("reply").value,"Done.");
  assert.deepEqual(calls,["review","approve","review"]);
});
test("auto-draft stops on changed chat, session, failed operation or extra part",async()=>{
  for(const change of ["tab","session","failed","multipart","reply","disable","manual"]){
    const {node,item,watch,tick,tab,drafts,state}=await startTransfer();
    await watch();
    if(change==="manual")node("reply").oninput({target:node("reply")});
    if(change==="manual")await node("review").onclick();
    await node("approve").onclick();
    results(item);
    if(change==="tab")tab.url+="1";
    if(change==="session")item.session="ses_B";
    if(change==="failed")item.failed=true;
    if(change==="multipart")item.total=2;
    if(change==="reply")state.reply.text="Different reply";
    if(change==="disable"){node("automatic").checked=false;node("automatic").onchange();}
    await tick();
    assert.equal(drafts.length,1,change);
  }
});

test("background windows, streaming replies and inactive mode never collect automatically",async()=>{
  const {state,node,watch,calls}=await startTransfer();
  state.focused=false;
  await watch();
  state.focused=true;
  state.reply={state:"generating"};
  await watch();
  node("automatic").checked=false;
  node("automatic").onchange();
  state.reply={state:"ready",text:"done"};
  await watch();
  assert.deepEqual(calls,[]);
  assert.equal(node("reply").value,"");
});

test("Check now preserves automatic drafting for the verified turn",async()=>{
  const {node,item,calls,tick,drafts}=await startTransfer("edit");
  assert.equal(node("import").textContent,"Check now");
  await node("import").onclick();
  assert.deepEqual(calls,["review"]);
  await node("approve").onclick();
  results(item);
  await tick();
  assert.equal(drafts.length,2);
});

test("an automatic check explains a paused or mismatched response and recovers on focus",async()=>{
  const {state,node,watch,calls}=await startTransfer();
  state.focused=false;
  await watch();
  assert.match(node("watch").textContent,/paused/);
  state.focused=true;
  const answer=state.reply;
  state.reply={state:"mismatch"};
  await watch();
  assert.match(node("watch").textContent,/doesn’t match/);
  assert.deepEqual(calls,[]);
  state.reply=answer;
  await watch();
  assert.deepEqual(calls,["review"]);
  assert.match(node("status").textContent,/Imported automatically/);
});

test("uncertain draft waits for a verified reply, then records once and requires approval",async()=>{
  const {state,node,watch,calls,data,drafts,item,tick}=await startTransfer("read","check");
  const ready=state.reply;
  for(const status of ["waiting","generating","mismatch"]){
    state.reply={state:status};
    await watch();
    assert.equal(data.has("webagent.v1.initial"),false);
    assert.deepEqual(calls,[]);
    assert.equal(node("insert").disabled,true);
  }
  state.reply=ready;
  await watch();
  await watch();
  assert.deepEqual(calls,["review"]);
  assert.equal(drafts.length,1);
  assert.deepEqual(JSON.parse(data.get("webagent.v1.initial")).seen,[0]);
  await node("approve").onclick();
  results(item);
  await tick();
  assert.equal(drafts.length,2);
});

test("switch rebuilds the preview and disconnects the old tab and watcher",async()=>{
  const {node,item,data,calls,watch,tick}=await startTransfer("read","check");
  item.canSwitch=true;
  item.turn="other";
  item.key="other";
  await tick();
  await node("switchChat").onclick();
  await watch();
  assert.deepEqual(calls,["switch"]);
  assert.equal(node("automatic").checked,false);
  assert.equal(node("text").textContent,"full history");
  assert.equal(data.has("webagent.chat.ses_test"),false);
});

test("failed or abandoned insertions cannot trigger automatic review",async()=>{
  for(const result of ["occupied","changed","access","missing","check"]){
    const {node,watch,calls}=await startTransfer("read",result);
    if(result==="check")node("unlink").onclick();
    await watch();
    assert.deepEqual(calls,[]);
  }
});

test("resuming in a fresh chat releases the old link even with a tool receipt",async()=>{
  const {item,node,data,tick}=await startTransfer();
  assert.ok(data.has("webagent.chat.ses_test"));
  Object.assign(item,{key:"fresh",turn:"fresh",continuation:false,receipt:"Read succeeded"});
  await tick();
  assert.equal(data.has("webagent.chat.ses_test"),false);
  assert.equal(node("automatic").checked,false);
  assert.match(node("status").textContent,/new ChatGPT/);
});

test("requests for missing results offer recovery without synthesizing a tool",async()=>{
  const {state,node,watch,calls}=await startTransfer(null);
  state.reply.text="Please paste the result of the start.txt read.";
  await watch();
  assert.deepEqual(calls,["review"]);
  assert.equal(node("part").textContent,"Missing tool request");
  assert.equal(node("repair").hidden,false);
  assert.equal(node("approve").textContent,"Finish with text anyway");
  node("reply").value="LANTERN-CORAL-INDIGO";
  node("reply").oninput({target:node("reply")});
  await node("review").onclick();
  assert.equal(node("repair").hidden,true);
  assert.equal(node("approve").textContent,"Submit final answer");
});

test("stale new-chat link requires manual insertion on the same tab and provider",async()=>{
  const item={id:"queue",session:"ses_test",key:"new",turn:"next",total:1,
    relay:true,interactive:true,coding:true,continuation:true,status:"Send results to the same chat",text:"result"};
  const {node,data,tab,drafts}=panel(item);
  await new Promise(setImmediate);
  const key="webagent.chat.ses_test";
  data.set(key,JSON.stringify({id:4,origin:"https://gemini.google.com",path:"/app",fresh:true,turn:"old"}));
  await node("insert").onclick();
  assert.equal(drafts.length,0);
  tab.url="https://gemini.google.com/app/test";
  tab.id=8;
  await node("insert").onclick();
  assert.equal(drafts.length,0);
  tab.id=4;
  await node("insert").onclick();
  assert.deepEqual(drafts,["result"]);
  assert.equal(JSON.parse(data.get(key)).path,"/app/test");
});

test("Gemini stays manual even when automation was enabled before the tab changed",async()=>{
  const item={id:"queue",session:"ses_test",key:"initial",turn:"one",total:1,
    relay:true,interactive:true,coding:true,status:"Start in fresh chat",text:"request",tool:"read"};
  const {node,tab,state,drafts,watch,calls,tick}=panel(item);
  await new Promise(setImmediate);
  node("automatic").checked=true;
  node("automatic").onchange();
  tab.url="https://gemini.google.com/app";
  await node("insert").onclick();
  assert.deepEqual(drafts,["request"]);
  assert.equal(node("automatic").checked,false);
  assert.equal(node("automatic").disabled,true);
  assert.match(node("assistHelp").textContent,/Manual mode/);
  tab.url+="/conversation";
  await watch();
  assert.equal(state.inspections,0);
  assert.deepEqual(calls,[]);
  await node("import").onclick();
  assert.deepEqual(calls,["review"]);
  await node("approve").onclick();
  results(item);
  await tick();
  assert.deepEqual(drafts,["request"]);
  await node("insert").onclick();
  assert.deepEqual(drafts,["request","result"]);
});

test("a Gemini tab cannot receive a pending ChatGPT result",async()=>{
  const {node,tab,item,drafts,watch,tick}=await startTransfer("read");
  await watch();
  await node("approve").onclick();
  results(item);
  tab.url="https://gemini.google.com/app";
  await tick();
  assert.equal(drafts.length,1);
});

function allowReads(node,paths){
  node("permission").value="read";
  node("permission").onchange();
  node("readFiles").value=paths;
}
test("opted-in verified ChatGPT reads run once, then draft the result",async()=>{
  for(const tool of ["read","batch"]){
    const {node,state,calls,watch,tick,item,drafts}=await startTransfer(tool);
    allowReads(node,"a, src/b");
    if(tool==="batch") state.review={args:["a","src/b"].map(path=>({tool:"read",args:{path}}))};
    await watch();
    await watch();
    assert.deepEqual(calls,["review","approve"]);
    results(item);
    await tick();
    assert.equal(drafts.length,2);
    node("unlink").onclick();
    assert.equal(node("readFiles").value,"");
    assert.equal(node("permission").value,"manual");
  }
});
test("auto-approval rejects unlisted, repaired, repeated and mixed calls",async()=>{
  for(const review of [{tool:"shell"},{tool:"write"},{tool:"edit"},{tool:"grep"},{tool:"glob"},
      {args:{path:"other"}},{duplicate:true},{normalized:true},{tool:null},
      {tool:"batch",args:[{tool:"read",args:{path:"a"}},{tool:"write",args:{path:"a"}}]}]){
    const {node,calls,state,watch}=await startTransfer();
    allowReads(node,"a");
    state.review=review;
    await watch();
    assert.deepEqual(calls,["review"]);
  }
});
test("a pasted read stays manual even for a listed file",async()=>{
  const {node,calls,state}=await startTransfer();
  allowReads(node,"a");
  node("reply").value=state.reply.text;
  await node("reply").oninput({inputType:"insertFromPaste",target:node("reply")});
  assert.deepEqual(calls,["review"]);
});

test("read and write mode forwards only verified file calls and never commands",async()=>{
  for(const tool of ["read","write","edit","shell","batch",null]){
    const {node,calls,state,watch}=await startTransfer(tool);
    node("permission").value="write";
    node("permission").onchange();
    node("readFiles").value="a";
    if(tool==="batch") state.review={args:[{tool:"write",args:{path:"a"}},{tool:"shell",args:{command:"pwd"}}]};
    await watch();
    assert.deepEqual(calls,["read","write","edit"].includes(tool)?["review","approve"]:["review"],String(tool));
  }
});
test("lowering permissions during a reply cancels automatic forwarding",async()=>{
  const {node,calls,watch}=await startTransfer("write");
  node("permission").value="write";
  node("permission").onchange();
  node("readFiles").value="a";
  const pending=watch();
  node("permission").value="read";
  node("permission").onchange();
  await pending;
  assert.deepEqual(calls,["review"]);
});
