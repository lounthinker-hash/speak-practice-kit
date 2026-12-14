// No persistent host access, no background polling and no page injection on install.
chrome.action.onClicked.addListener(async (tab) => {
  if (!tab.id || !tab.url) return;
  const url = new URL(tab.url);
  if (url.origin !== 'https://speak.51learning.com.cn' ||
      !['/nextpractice','/home'].includes(url.pathname)) {
    await chrome.tabs.create({url: chrome.runtime.getURL("preview.html")});
    return;
  }
  await chrome.scripting.executeScript({
    target: {tabId:tab.id},
    world: 'MAIN',
    files: ['practice-runner.js']
  });
});
