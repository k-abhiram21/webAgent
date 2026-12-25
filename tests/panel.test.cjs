const test=require("node:test");
const assert=require("node:assert/strict");
const vm=require("node:vm");
const fs=require("node:fs");

// Run the actual side panel handlers against an in-memory native port.
function panel(item) {
  const elements={};
  const node=id=>elements[id]??={value:"",textContent:"",children:[],setAttribute(){},scrollIntoView(){}};
  let receive,clock;
  const data=new Map();
  const port={
    onMessage:{addListener:fn=>receive=fn},onDisconnect:{addListener(){}},
    postMessage(req){
      const response=req.action==="review"?{token:"t"}:
        req.action==="approve"?{accepted:true}:{...item,index:req.index??0};
      queueMicrotask(()=>receive(response));
    }
  };
  const ctx=vm.createContext({
    chrome:{commands:{getAll:async()=>[]},runtime:{connectNative:()=>port,onMessage:{addListener(){}}}},
    document:{getElementById:node,body:{classList:{toggle(){}}},addEventListener(){}},
    setInterval(fn,n){if(n===650)clock=fn;},
    localStorage:{getItem:k=>data.get(k),setItem:(k,v)=>data.set(k,v),removeItem:k=>data.delete(k)}
  });
  for(const file of ["progress","reply","panel"])
    vm.runInContext(fs.readFileSync(require.resolve("../browser/"+file+".js"),"utf8"),ctx);
  return {node,data,tick:()=>clock()};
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
