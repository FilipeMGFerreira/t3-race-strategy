// Shows the page in the language of window.t3Catalog (English text: translation).
// In a key, {n} is a number and {} is any text. In a translation, {} takes them in order and {2} takes the second.
// "element-id|Text" applies only inside that element, and "th|Text" is the short form for a table heading. Put translate="no" on names and messages people wrote.
(() => {
  const exact = new Map(), patterns = [], cache = new Map();
  for (const [key, value] of Object.entries(window.t3Catalog)) {
    if (!/\{n?\}/.test(key)) { exact.set(key, value); continue; }
    const source = key.split(/(\{n?\})/).map(part => part === '{}' ? '(.+?)' : part === '{n}' ? '([+−-]?\\d[\\d.,:]*)'
      : part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('');
    patterns.push({match:new RegExp('^' + source + '$', 's'), value, weight:key.replace(/\{n?\}/g, '').length});
  }
  patterns.sort((a, b) => b.weight - a.weight);

  function pieces(text, separator) {
    const parts = text.split(separator);
    if (parts.length < 2) return null;
    const done = parts.map((part, index) => index % 2 ? part : lookUp(part) ?? part).join('');
    return done === text ? null : done;
  }
  function find(text) {
    if (exact.has(text)) return exact.get(text);
    const listed = pieces(text, /(\s*·\s*)/);
    if (listed || text.includes('·')) return listed;
    for (const {match, value} of patterns) {
      const found = text.match(match);
      if (!found) continue;
      let next = 0;
      return value.replace(/\{(\d?)\}/g, (_, number) => {
        const part = found[number ? Number(number) : ++next];
        return lookUp(part) ?? part;
      });
    }
    return pieces(text, /((?<=[.?!])\s+(?=[A-Z]))/);
  }
  function lookUp(text) {
    if (!/[A-Za-z]/.test(text)) return null;
    if (!cache.has(text)) {
      if (cache.size > 5000) cache.clear();
      cache.set(text, find(text));
    }
    return cache.get(text);
  }
  function translate(raw, id, heading) {
    const text = String(raw ?? ''), core = text.trim().replace(/\s+/g, ' ');
    if (!core) return text;
    const done = exact.get(id + '|' + core) ?? (heading ? exact.get('th|' + core) : null) ?? lookUp(core);
    return done == null ? text : text.match(/^\s*/)[0] + done + text.match(/\s*$/)[0];
  }

  const attributes = ['title', 'aria-label', 'placeholder', 'data-label', 'data-compare', 'data-column'];
  const written = new WeakMap(), originals = new WeakMap();
  const skipped = element => !element || element.closest('script,style,textarea,[translate="no"]');
  function paintText(node) {
    if (written.get(node) === node.data || skipped(node.parentElement)) return;
    const parent = node.parentElement, next = translate(node.data, parent.id, parent.closest('th'));
    if (next === node.data) return;
    // Without a value, an option submits its text. Keep that in English.
    if (parent.localName === 'option' && !parent.hasAttribute('value')) parent.value = node.data.trim();
    originals.set(node, node.data);
    written.set(node, next);
    node.data = next;
  }
  function paintAttribute(element, name) {
    const value = element.getAttribute(name);
    if (!value || element.closest('[translate="no"]')) return;
    const done = written.get(element) ?? {};
    if (done[name] === value) return;
    const next = translate(value, element.id);
    if (next === value) return;
    written.set(element, {...done, [name]:next});
    element.setAttribute(name, next);
  }
  function paint(node) {
    if (node.nodeType === Node.TEXT_NODE) return paintText(node);
    if (node.nodeType !== Node.ELEMENT_NODE) return;
    const walker = document.createTreeWalker(node, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    for (let next = node; next; next = walker.nextNode()) {
      if (next.nodeType === Node.TEXT_NODE) paintText(next);
      else for (const name of attributes) if (next.hasAttribute(name)) paintAttribute(next, name);
    }
  }
  // Runs before the browser draws, so English is never seen.
  new MutationObserver(records => {
    for (const record of records) {
      if (record.type === 'childList') record.addedNodes.forEach(paint);
      else if (record.type === 'characterData') paintText(record.target);
      else paintAttribute(record.target, record.attributeName);
    }
  }).observe(document, {subtree:true, childList:true, characterData:true, attributes:true, attributeFilter:attributes});

  // Text that never becomes part of the page.
  for (const name of ['alert', 'confirm']) {
    const show = window[name].bind(window);
    window[name] = text => show(translate(text));
  }
  for (const type of [HTMLInputElement, HTMLSelectElement, HTMLTextAreaElement]) {
    const set = type.prototype.setCustomValidity;
    type.prototype.setCustomValidity = function (text) { set.call(this, translate(text)); };
  }
  for (const name of ['fillText', 'strokeText', 'measureText']) {
    const draw = CanvasRenderingContext2D.prototype[name];
    CanvasRenderingContext2D.prototype[name] = function (text, ...rest) { return draw.call(this, translate(text), ...rest); };
  }
  // For code that needs the English behind a text on the page.
  window.t3EnglishText = node => originals.get(node) ?? node.data;
})();
