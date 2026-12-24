const {test} = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const source = require("node:fs").readFileSync(require.resolve("../browser/draft.js"), "utf8");
const url = "https://chatgpt.com/c/test";
function fixture() {
  const box = {
    tagName:"TEXTAREA",value:"",isConnected:true,
    getClientRects:()=>[{}],getAttribute:()=>null,querySelector:()=>null,
    focus(){doc.activeElement = this;}
  };
  const doc = {
    visibilityState:"visible",getElementById:id=>id==="prompt-textarea"?box:null,
    execCommand(command,_,text){
      assert.equal(command,"insertText");
      box.value = text;
      return true;
    }
  };
  const location = new URL(url);
  const fill = vm.runInNewContext(source+"\nfillChatGPTDraft", {
    document:doc, location, setTimeout:fn=>fn()
  });
  return {box,doc,location,fill};
}

test("reject changed, background, wrong-origin and occupied targets", async () => {
  const {doc,location,box,fill} = fixture();
  assert.equal(await fill("x",url+"y"),"changed");
  doc.visibilityState="hidden";
  assert.equal(await fill("x",url),"changed");
  doc.visibilityState="visible";
  box.value="keep draft";
  assert.equal(await fill("x",url),"occupied");
  location.hostname="chatgpt.com.example.org";
  assert.equal(await fill("x",location.href),"changed");
  assert.equal(box.value,"keep draft");
});

test("verify the entire draft and flag partial or lost insertions", async () => {
  const {doc,box,fill}=fixture();
  const text="  <tag>\n\n  β ".repeat(680);
  assert.equal(await fill(text,url),"ok");
  assert.equal(box.value,text);
  box.value="";
  doc.execCommand=()=>{box.value="partial";return true};
  assert.equal(await fill(text,url),"check");
  box.value="";
  box.readOnly=true;
  assert.equal(await fill(text,url),"missing");
});

test("no injection without a temporary ChatGPT grant", async () => {
  for (const tab of [{id:1},{id:2,url:"https://other.example/"}]) {
    const chrome={tabs:{query:async()=>[tab]}};
    const insert=vm.runInNewContext(source+"\ninsertDraft",{chrome,URL});
    assert.equal(await insert("private"),"access");
  }
});
