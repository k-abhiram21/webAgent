const {test}=require("node:test");
const assert=require("node:assert/strict");
const vm=require("node:vm");
const source=require("node:fs").readFileSync(require.resolve("../browser/reply.js"),"utf8");
const xml='<opencode:tool name="read">\n{"path":"a"}\n</opencode:tool>';
function fixture(gem=false) {
  const location=new URL(gem?"https://gemini.google.com/app/abc":"https://chatgpt.com/c/abc");
  const node=(innerText,user=false)=>({innerText,dataset:{messageAuthorRole:user?"user":"assistant"},
    matches:()=>user,closest:()=>null,getClientRects:()=>[1],checkVisibility:()=>true,
    querySelector:()=>null,querySelectorAll:()=>[]});
  const answer=node("XML\n"+xml);
  answer.querySelectorAll=()=>[node(xml)];
  const turns=[node("my prompt",true),answer];
  const doc={visibilityState:"visible",querySelectorAll:s=>s.startsWith("button")?[]:turns};
  const storage={};
  const localStorage={getItem:k=>storage[k],setItem:(k,v)=>storage[k]=v,removeItem:k=>delete storage[k]};
  const api=vm.runInNewContext(source+"\n;({inspectChat,chatLink,replyStatus})",{
    document:doc,location,URL,localStorage,setTimeout:fn=>{doc.change?.();fn();}
  });
  return {doc,answer,node,turns,...api,storage,read:(collect=true)=>api.inspectChat(location.href,"my prompt",collect)};
}
for(const gem of [false,true])test((gem?"Gemini":"ChatGPT")+" collects a stable matching answer only on request",async()=>{
  const {read,doc,answer,turns,node}=fixture(gem);
  assert.equal((await read(false)).text,undefined);
  assert.equal((await read()).text,xml);
  answer.innerText="All three passed.";
  answer.querySelectorAll=()=>[];
  assert.equal((await read()).text,answer.innerText);
  doc.change=()=>answer.innerText+="!";
  assert.equal((await read()).state,"generating");
  turns[0].innerText="different";
  assert.equal((await read()).state,"mismatch");
  turns.push(node("my prompt",true));
  assert.equal((await read()).state,"waiting");
  doc.visibilityState="hidden";
  assert.equal((await read()).state,"changed");
});
test("ChatGPT heading fallback with no author attributes",async()=>{
  const {read,doc,turns,node}=fixture();
  doc.querySelectorAll=s=>s==="h4"?turns.map((parentElement,i)=>Object.assign(node(i?"ChatGPT said:":"You said:"),{parentElement})):[];
  assert.equal((await read()).text,xml);
});
test("generation, stalled responses and mixed XML never silently run",async()=>{
  const {read,answer,doc,node,replyStatus}=fixture();
  answer.innerText+="\nDo another thing";
  assert.equal((await read()).state,"ambiguous");
  doc.querySelectorAll=()=>[node("Stop")];
  assert.equal((await read()).state,"generating");
  assert.match(replyStatus("generating",90000),/missing step/);
});
test("links allow a fresh chat to acquire its ID, then refuse changed tabs and paths",()=>{
  const {chatLink,storage}=fixture();
  const item={session:"one",turn:"t",text:"private"};
  const tab={id:12,url:"https://chatgpt.com/"};
  chatLink.remember(item,tab);
  tab.url+="c/abc";
  assert.ok(chatLink.matches(chatLink.load(item),tab,"t"));
  chatLink.remember(item,tab);
  assert.equal(chatLink.matches(chatLink.load(item),{...tab,id:15},"t"),false);
  assert.equal(chatLink.matches(chatLink.load(item),{...tab,url:tab.url+"x"},"t"),false);
  assert.equal(chatLink.load({...item,session:"two"}),null);
  assert.ok(!JSON.stringify(storage).includes("private"));
  chatLink.forget(item);
  assert.equal(chatLink.load(item),null);
});

test("summary import restores rendered headings only in checkpoint mode",async()=>{
  const {answer,inspectChat,read}=fixture();
  answer.querySelectorAll=()=>[];
  answer.innerText="Objective\nFix tiles\nNext Move\nTest";
  assert.equal((await read()).text,answer.innerText);
  const collect=()=>inspectChat("https://chatgpt.com/c/abc","my prompt",true,true);
  assert.equal((await collect()).text,"## Objective\nFix tiles\n## Next Move\nTest");
  answer.innerText+="\n"+xml;
  assert.equal((await collect()).state,"incomplete");
});

test("automatic matching requires the current marker and rejects extra prompt text",async()=>{
  const {turns,inspectChat}=fixture();
  const prompt="hello\n\n[WebAgent turn unique]";
  const read=()=>inspectChat("https://chatgpt.com/c/abc",prompt,true,false,true);
  for(const old of ["hello",prompt+" extra",prompt.replace("unique","earlier")]){
    turns[0].innerText=old;
    assert.equal((await read()).state,"mismatch");
  }
  turns[0].innerText=prompt;
  assert.equal((await read()).text,xml);
});

test("a tagged prompt surrounded by chat controls still requires a complete match",async()=>{
  const {turns,inspectChat}=fixture();
  const prompt="hello\n\n[WebAgent turn unique]";
  const read=()=>inspectChat("https://chatgpt.com/c/abc",prompt,true,false,true);
  turns[0].innerText=prompt+"\nShow less";
  assert.equal((await read()).state,"ready");
  turns[0].innerText="You said:\n"+prompt+"\nEdit message\nShow more";
  let body=prompt;
  turns[0].cloneNode=()=>({querySelectorAll:()=>[{remove(){}}],textContent:body});
  assert.equal((await read()).state,"ready");
  body+=" added text";
  assert.equal((await read()).state,"mismatch");
});

test("ChatGPT rendered code must match every original span and the whole marked turn",async()=>{
  const {turns,inspectChat}=fixture();
  const marker="[WebAgent turn b319aea2-06f]";
  const expected=["Example:", "```xml",xml,"```","Treat `pattern` as text.",marker].join("\n");
  const shown=["You said:","Example:",xml,"Treat pattern as text.",marker,"Show more"].join("\n");
  const nodes=[{closest:()=>({}),textContent:xml},{closest:()=>null,textContent:"pattern"}];
  turns[0].querySelectorAll=s=>s==="code"?nodes:[];
  const read=()=>inspectChat("https://chatgpt.com/c/abc",expected,true,false,true);
  for(const wrong of [shown.replace(marker,""),shown.replace("pattern","bad"),shown+"extra"]){
    turns[0].innerText=wrong;
    assert.equal((await read()).state,"mismatch");
  }
  turns[0].innerText=shown;
  assert.equal((await read()).text,xml);
  nodes[1].textContent="other";
  assert.equal((await read()).state,"mismatch");
  nodes.pop();
  assert.equal((await read()).state,"mismatch");
});

test("slow transfers keep specific mismatch and incomplete diagnostics",()=>{
  const {replyStatus}=fixture();
  for(const state of ["mismatch","incomplete"])
    assert.equal(replyStatus(state,120000),replyStatus(state,0));
});

test("Gemini collapsed query ignores only its duplicate accessibility preview",async()=>{
  const {turns,inspectChat}=fixture(true);
  const expected="Read reef.txt next.\n[WebAgent turn 55de1e67-4d4]";
  const label="You said Read reef…";
  const read=()=>inspectChat("https://gemini.google.com/app/abc",expected,true,false,true);
  for(const value of [expected,expected+" extra",expected.replace("reef","tide"),expected.replace("55de","old")]){
    turns[0].innerText=label+"\n"+value;
    turns[0].cloneNode=()=>{
      const copy={textContent:label+value,querySelectorAll:selector=>
        selector==="h5.cdk-visually-hidden.screen-reader-user-query-label"
          ? [{remove(){copy.textContent=value;}}] : []};
      return copy;
    };
    assert.equal((await read()).state,value===expected?"ready":"mismatch");
  }
});
