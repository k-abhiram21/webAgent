// Extension-origin storage only. Never persist document or reply text.
const checkpoints = (() => {
  const prefix = "webagent.v1.";
  const limit = 12;

  function read(part) {
    const valid = i => Number.isInteger(i) && i >= 0 && i < part.total;
    const state = {seen: new Set(), last: null};
    if (!part?.key) return state;
    let saved;
    try {
      saved = JSON.parse(localStorage.getItem(prefix + part.key));
    } catch (e) {
      if (e instanceof SyntaxError) return state;
      throw e;
    }
    if (saved?.total === part.total && Array.isArray(saved.seen) && saved.seen.every(valid)) {
      state.seen = new Set(saved.seen);
      if (state.seen.has(saved.last)) state.last = saved.last;
    }
    return state;
  }

  function save(part, state) {
    const key = prefix + part.key;
    const others = Object.keys(localStorage).filter(k => k.startsWith(prefix) && k !== key);
    if (others.length >= limit) {
      others.sort((a,b) => timestamp(a) - timestamp(b));
      for (const k of others.slice(0, others.length-limit+1)) localStorage.removeItem(k);
    }
    localStorage.setItem(key, JSON.stringify({
      total:part.total, seen:[...state.seen], last:state.last, updated:Date.now()
    }));
  }

  function timestamp(key) {
    try { return JSON.parse(localStorage.getItem(key)).updated || 0; }
    catch { return 0; }
  }

  function next(state) {
    let i = 0;
    while (state.seen.has(i)) i++;
    return i;
  }

  return {read, save, next, clear: part => localStorage.removeItem(prefix + part.key)};
})();
