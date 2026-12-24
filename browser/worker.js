chrome.action.onClicked.addListener(tab => {
  if (chrome.sidePanel) {
    chrome.sidePanel.open({windowId:tab.windowId}).catch(openTab);
  } else openTab();
});
function openTab() {
  return chrome.tabs.create({url:chrome.runtime.getURL("panel.html")});
}
async function dispatch(command) {
  if (command !== "copy-next") return;
  return chrome.runtime.sendMessage({copy:true}).catch(()=>{});
}
chrome.commands.onCommand.addListener(dispatch);
