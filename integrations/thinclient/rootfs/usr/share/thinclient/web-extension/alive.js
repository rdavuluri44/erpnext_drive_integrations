// P198 fault reports (owner, 28 December 2026; docs/guides/fault-logs.md): the background asks whether the page
// answers (the Desk's extension every frame of its window every 2 seconds, NET_EVERY; the Web window's each tab's top
// frame every 5 seconds, WF_EVERY), as the Windows client's main process asks its pages. This frame answers at once,
// and whether it is out of sight; a page that stands still cannot answer. Nothing of the page goes with it.
// Written with AI assistance (Claude).
chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (!msg || msg.type !== 'tc-alive' || sender.id !== chrome.runtime.id) return false;
  reply({alive: true, hidden: document.visibilityState === 'hidden'});
  return false;
});
