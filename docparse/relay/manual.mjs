import {selection} from "./selection.mjs";
import {spawn} from "node:child_process";
import {createInterface} from "node:readline";
import {manualModel} from "./provider.mjs";

// Local OpenCode bookkeeping only. The web service exposes no token window.
const localContext=128000;
const providerID="webagent";
const providerURL=new URL("./provider.mjs",import.meta.url).href;

function start(python,root) {
  const child=spawn(python,["-I","-m","docparse.native",root],{
    cwd:root,detached:true,stdio:["pipe","pipe","ignore"]
  });
  const controller=new AbortController();
  const stop=()=>child.stdin.end();
  const ready=new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>{stop();reject(Error("WebAgent startup timed out."));},8000);
    const fail=()=>{
      clearTimeout(timer);
      const error=Error("WebAgent helper stopped. Check the installation and restart OpenCode.");
      controller.abort(error);
      reject(error);
    };
    child.once("error",fail);
    child.once("exit",fail);
    child.stdin.on("error",fail);
    createInterface({input:child.stdout}).once("line",line=>{
      clearTimeout(timer);
      try {
        const data=JSON.parse(line);
        if(data.error) return reject(Error(data.error));
        resolve({WEBAGENT_INBOX:data.folder,WEBAGENT_STATE:data.state,
          WEBAGENT_ROOT:root,WEBAGENT_CONTEXT:String(localContext)});
      } catch { stop(); fail(); }
    });
  });
  return {ready,stop,signal:controller.signal};
}

export function manualPlugin(python) {
  return {id:"webagent-manual",async setup(ctx){
    // The dedicated launcher and study panel already own their providers.
    if(process.env.WEBAGENT_INBOX) return;
    const root=ctx.location.directory;
    const sessions=new Set();
    const summaries=new Set();
    let helper,owner,timer,active=false;
    function close(){
      clearTimeout(timer);
      helper?.stop();
      helper=owner=undefined;
    }
    function acquire(sid){
      clearTimeout(timer);
      if(helper?.signal.aborted) close();
      helper ??= start(python,root);
      owner=sid;
      return helper;
    }
    function idle(ms){
      timer=setTimeout(close,ms);
      timer.unref?.();
    }

    await ctx.rpc.register(selection,{
      async select({selected}){
        if(!selected){
          if(!active) close();
          return {ready:false};
        }
        if(active) return {ready:false};
        if(helper && !helper.signal.aborted) return {ready:true};
        const candidate=acquire(undefined);
        idle(60000);
        try {
          await candidate.ready;
          return {ready:true};
        } catch {
          if(candidate===helper && !active) close();
          return {ready:false};
        }
      }
    });
    const language=manualModel(async(options,invoke)=>{
      const sid=options.headers?.["x-opencode-session-id"];
      if(!sid || !/^ses_[a-zA-Z0-9]+$/.test(sid)) throw Error("Manual Relay requires an OpenCode session.");
      if(active) throw Error("Finish the current WebAgent request first.");
      active=true;
      clearTimeout(timer);
      sessions.add(sid);
      try {
        const current=acquire(sid);
        const env=await current.ready;
        const signals=[current.signal,options.abortSignal].filter(Boolean);
        const signal=AbortSignal.any(signals);
        signal.throwIfAborted();
        const result=await invoke(env,signal,summaries.delete(sid));
        idle(result[0].type==="text"?15000:120000);
        return result;
      } catch(error) { close(); throw error; }
      finally { active=false; }
    });
    await ctx.provider.transform(editor=>{
      if(editor.get(providerID)) return;
      editor.update(providerID,p=>{
        p.name="WebAgent";
        p.activation="enabled";
        p.package="aisdk:"+providerURL;
      });
      editor.models.update(providerID,"relay",m=>{
        m.name="Manual Relay";
        m.limit={...m.limit,context:localContext,output:8000};
      });
    });
    await ctx.aisdk.hook("sdk",e=>{
      if(e.package===providerURL) e.sdk={languageModel:()=>language};
    },{providerID});
    await ctx.session.hook("experimental.model.resolve",e=>{
      if(e.kind==="primary"){
        summaries.delete(e.sessionID);
        if(e.model.providerID===providerID) sessions.add(e.sessionID);
        else {
          sessions.delete(e.sessionID);
          if(owner===e.sessionID && !active) close();
        }
      } else if(e.kind==="title" && e.model.providerID===providerID){
        sessions.add(e.sessionID);
      } else if(["compaction","title"].includes(e.kind) && sessions.has(e.sessionID) &&
                e.model.providerID!==providerID){
        // OpenCode falls back to the session model when an auxiliary
        // selection cannot resolve. Never delegate this relay to a paid helper.
        e.model={providerID,id:"relay"};
      }
    });
    await ctx.session.hook("compaction",e=>{summaries.add(e.sessionID);},{providerID});
    await ctx.permission.hook("evaluate",e=>{
      if(sessions.has(e.sessionID) && ["edit","write","shell"].includes(e.action) && e.effect==="allow")
        e.effect="ask";
    });
    return close;
  }};
}
