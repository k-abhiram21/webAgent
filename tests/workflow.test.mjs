import test from "node:test";
import assert from "node:assert/strict";
import {nextBatch, failedResult} from "../docparse/relay/provider.mjs";
import {renderRelayPrompt} from "../docparse/relay/prompt.mjs";

const result = (value, toolName="read") => ({
    type:"tool-result", toolCallId:"abc", toolName, output:{type:"text", value}
});

test("only matching, successful native receipts offer another group", () => {
    const batch={ids:["abc"],remaining:[{tool:"read",args:{path:"a"}}]};
    const messages=[{role:"tool",content:[result("ok")]}];
    assert.equal(nextBatch(batch,messages),batch.remaining);
    assert.equal(nextBatch({...batch,ids:["other"]},messages),undefined);
    assert.equal(nextBatch(batch,[...messages,{role:"user"}]),undefined);
    for(const output of [{type:"execution-denied"},{type:"error-json"},
        {type:"json",value:{error:{type:"tool.execution"}}},undefined]){
        assert.equal(nextBatch(batch,[{role:"tool",content:[{...result(""),output}]}]),undefined);
    }
    assert.equal(failedResult(result("Exit code: 1")),false);
    assert.equal(failedResult(result("Exit code: 0","shell")),false);
    assert.equal(failedResult(result("failed\nExit code: 1","shell")),true);
});

test("brief results keep diagnostics and leave the full transcript intact", () => {
    const config={relay:{instruction:"help",promptMode:"conversation"}};
    const user={role:"user",content:[{type:"text",text:"task"}]};
    const prev=renderRelayPrompt({prompt:[user]},config).conversation;
    const value="start"+"a".repeat(4900)+"\nError: missing import\n"+"b".repeat(4900)+"end";
    const options={prompt:[user,{role:"tool",content:[result(value)]}]};
    const brief=renderRelayPrompt(options,config,prev,"brief");
    const full=renderRelayPrompt(options,config,prev);
    assert.match(brief.prompt,/start.*Shortened output.*missing import.*end/s);
    assert.ok(brief.prompt.length<9000 && full.prompt.includes(value));
    assert.deepEqual(brief.conversation.history,full.conversation.history);
});

import {checkpointPrompt,conversationFingerprint} from "../docparse/relay/prompt.mjs";

test("short checkpoint verifies history and reply, keeps unseen tools and falls back on drift",()=>{
    const cfg={relay:{promptMode:"conversation"}};
    const message=(role,text)=>({role,content:[{type:"text",text}]});
    const user=message("user","original instructions");
    const reply=message("assistant","file content ".repeat(1100));
    const prior=renderRelayPrompt({prompt:[user],tools:[{name:"read"}]},cfg).conversation;
    prior.answer=conversationFingerprint([reply],cfg);
    const value="begin"+"x".repeat(8500)+"ERROR end";
    const request=message("user","<template>\n## Objective\n## Next Move\n</template>");
    const messages=[user,reply,{role:"tool",content:[result(value)]},request];
    const saved=checkpointPrompt(messages,cfg,prior);
    assert.ok(saved.sameChat && saved.short.length<9800 && saved.short.includes(value));
    assert.ok(!saved.short.includes("file content") && saved.full.includes("file content"));
    assert.ok(saved.full.includes("original instructions"));
    const drift=checkpointPrompt([message("user","amended"),...messages.slice(1)],cfg,prior);
    assert.ok(!drift.sameChat && drift.full===drift.short && drift.full.includes("amended"));
    const changed=checkpointPrompt(messages,cfg,{...prior,answer:null});
    assert.ok(changed.short.includes("file content"));
    assert.throws(()=>checkpointPrompt([user],cfg,prior),/normal prompts/);
});
