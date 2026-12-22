// History-API router shared by all views (no circular imports with app.js).
let renderFn = () => {};
export const onRoute = (fn) => { renderFn = fn; };

export function navigate(href, { replace = false } = {}) {
  const url = new URL(href, location.origin);
  if (url.origin !== location.origin) { location.assign(href); return; }
  const next = url.pathname + url.search + url.hash;
  history[replace ? 'replaceState' : 'pushState'](null, '', next);
  renderFn();
}

/** Update the address bar without re-rendering (e.g. a new conversation gets its id). */
export const setUrl = (href) => history.replaceState(null, '', href);
