(() => {
  const KEY = "kvb-session";
  const HEADER = "X-Kvb-Session";
  const native = window.fetch.bind(window);
  const token = () => {
    try {
      return window.sessionStorage.getItem(KEY);
    } catch {
      return null;
    }
  };
  window.fetch = (input, init = {}) => {
    const held = token();
    const target = new URL(input instanceof Request ? input.url : String(input), window.location.href);
    if (target.origin !== window.location.origin) {
      return native(input, init);
    }
    if (!held) {
      return LoadBar.track(target.pathname, native(input, init));
    }
    const headers = new Headers(init.headers || (input instanceof Request ? input.headers : undefined));
    headers.set(HEADER, held);
    return LoadBar.track(target.pathname, native(input, {...init, headers}));
  };
})();
