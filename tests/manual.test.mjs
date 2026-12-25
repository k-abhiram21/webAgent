import test from "node:test";
import assert from "node:assert/strict";
import {manualPlugin} from "../docparse/relay/manual.mjs";

test("Manual Relay only tightens permissions in relay sessions",async()=>{
  const previous=process.env.WEBAGENT_INBOX;
  delete process.env.WEBAGENT_INBOX;
  try {
    const hooks={},hook=(name,fn)=>{hooks[name]=fn;};
    const provider={},model={};
    const dispose=await manualPlugin("unused").setup({
      location:{directory:process.cwd()},rpc:{register(){}},
      session:{hook},permission:{hook},aisdk:{hook},
      provider:{transform:fn=>fn({get:()=>undefined,update:(id,f)=>f(provider),
        models:{update:(id,name,f)=>f(model)}})}
    });
    assert.equal(provider.activation,"enabled");
    assert.equal(model.name,"Manual Relay");
    assert.equal(model.limit.context,128000);
    const select=providerID=>hooks["experimental.model.resolve"]({sessionID:"ses_a",kind:"primary",model:{providerID}});
    const effect=(sessionID,action,effect="allow")=>{
      const e={sessionID,action,effect};
      hooks.evaluate(e);
      return e.effect;
    };
    select("webagent");
    for(const action of ["shell","write","edit"]){
      assert.equal(effect("ses_a",action),"ask");
      assert.equal(effect("ses_b",action),"allow");
      assert.equal(effect("ses_a",action,"deny"),"deny");
    }
    select("example");
    assert.equal(effect("ses_a","shell"),"allow");
    dispose();
    process.env.WEBAGENT_INBOX="dedicated";
    assert.equal(await manualPlugin("unused").setup({}),undefined);
  } finally {
    if(previous===undefined) delete process.env.WEBAGENT_INBOX;
    else process.env.WEBAGENT_INBOX=previous;
  }
});
