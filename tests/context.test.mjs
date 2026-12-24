import test from "node:test";
import assert from "node:assert/strict";
import {mkdtemp, readFile, writeFile, readdir, rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {setTimeout as sleep} from "node:timers/promises";

test("provider isolates session cursors, sends deltas and resets after a tool-free checkpoint", async t => {
  const dir = await mkdtemp(join(tmpdir(),"webagent-test-"));
  t.after(()=>rm(dir,{recursive:true,force:true}));
  Object.assign(process.env, {WEBAGENT_INBOX:dir, WEBAGENT_STATE:dir,
    WEBAGENT_MODE:"coding",WEBAGENT_ROOT:dir,WEBAGENT_FRESH:"0"});
  const {createWebAgent}=await import("../docparse/relay/provider.mjs?coding-test");
  const model = createWebAgent();
  const msg=(text,role="user")=>({role,content:[{type:"text",text}]});
  const first=msg("original private question");
  const follow=[first,msg("first reply","assistant"),msg("follow up")];
  async function round(sid,prompt,summary=false,reply) {
    const work=model.languageModel(summary?"checkpoint":"relay").doGenerate({
      headers:{"x-opencode-session-id":sid},prompt,tools:[{name:"read"}]});
    for(let i=0;i<100;i++){
      const f=(await readdir(dir)).find(n=>n.endsWith(".request"));
      if(!f){await sleep(10);continue;}
      const r=JSON.parse(await readFile(join(dir,f)));
      await writeFile(join(dir,r.id+".reply"),JSON.stringify({id:r.id,...(reply ?? {text:summary?"## Objective\nContinue":"first reply"})}));
      const answer=await work;
      if(reply) r.answer=answer.content;
      return r;
    }
    assert.fail("provider did not publish");
  }
  assert.equal((await round("ses_A",[first])).continuation,false);
  const delta=await round("ses_A",follow);
  assert.equal(delta.continuation,true);
  assert.doesNotMatch(delta.prompt,/original private question/);
  assert.equal((await round("ses_B",follow)).continuation,false);
  const summary=await round("ses_A",[...follow,msg("<template>## Objective</template>")],true);
  assert.deepEqual(summary.tools,[]);
  assert.equal(summary.summary,true);
  assert.doesNotMatch(summary.prompt,/Available tools|original private question/);
  assert.equal((await round("ses_A",follow)).continuation,false);
  assert.doesNotMatch(await readFile(join(dir,"ses_A.json"),"utf8"),/original private question|first reply/);

  // Each native group needs a new approval, but the chat receives one combined delta.
  const prompt=[first];
  let calls=Array.from({length:21},(_,i)=>({tool:"read",args:{path:"file"+i}}));
  for(const count of [10,20,21]){
    const {answer}=await round("ses_C",prompt,false,{calls});
    const content=answer.map(p=>({...p,input:JSON.parse(p.input)}));
    prompt.push({role:"assistant",content},{role:"tool",content:content.map(p=>({
      type:"tool-result",toolName:p.toolName,toolCallId:p.toolCallId,
      output:{type:"text",value:p.input.path}
    }))});
    calls=calls.slice(10);
    assert.equal(21-calls.length,count);
  }
  const receipts=await round("ses_C",prompt);
  assert.equal(receipts.outcome.length,21);
  assert.equal(receipts.remaining,undefined);
  assert.match(receipts.prompt,/file0\b.*file20\b/s);
});
