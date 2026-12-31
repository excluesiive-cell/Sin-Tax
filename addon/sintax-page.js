// Added for Sin Tax. Passes on the sales the History tab saved in this browser, whenever they change.
(() => {
  const seen = {};
  const look = () => {
    if (!chrome.runtime?.id) return clearInterval(timer); // the add-on was reloaded
    for (const k of Object.keys(localStorage)) {
      const m = k.match(/^poeh:.+?:sales:(.+)$/);
      const v = m && localStorage.getItem(k);
      if (!v || seen[k] === v) continue;
      seen[k] = v;
      try { chrome.runtime.sendMessage({ sintax: true, league: m[1], sales: JSON.parse(v) }); } catch { /* try again on the next change */ }
    }
  };
  const timer = setInterval(look, 5000);
})();
