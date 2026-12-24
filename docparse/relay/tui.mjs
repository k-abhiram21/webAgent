import {selection} from "./selection.mjs";

export default {
  id:"webagent-manual",
  setup(ctx){
    if(process.env.WEBAGENT_INBOX) return;
    let selected=false,closed=false,changing=false;
    const current=()=>{
      const model=ctx.ui.model.current();
      return model?.providerID==="webagent" && model.modelID==="relay";
    };
    async function update(){
      if(closed || changing || selected===current()) return;
      selected=current();
      changing=true;
      try {
        const {ready}=await ctx.client.rpc(selection).select({selected},{location:ctx.location});
        if(selected && current() && !closed) ctx.ui.toast.show({
          variant:ready?"success":"warning",
          message:ready?"Manual Relay ready. Send a task, then open WebAgent in Brave.":
            "WebAgent is busy. Stop sharing in the other window before sending."
        });
      } catch {
        if(selected && !closed) ctx.ui.toast.show({variant:"warning",message:"WebAgent could not start early. Send a task to retry."});
      } finally { changing=false; }
    }
    // Local picker drafts don't emit session.model.selected until submission.
    const timer=setInterval(update,400);
    return ()=>{closed=true;clearInterval(timer);};
  }
};
