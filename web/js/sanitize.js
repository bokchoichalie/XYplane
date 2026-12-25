// Allow-list sanitizer for the `html` widget kind (PROTOCOL.md section 2).

export const ALLOWED_TAGS = new Set(
  "b i u em strong br p div span font a table thead tbody tr td th ul ol li sub sup h1 h2 h3 h4 hr pre code".split(" "),
);
export const ALLOWED_ATTRS = new Set(
  "style color href colspan rowspan align cellspacing cellpadding width".split(" "),
);
// Removed with their content; any other unknown tag keeps its children.
const DROP_WITH_CONTENT = new Set(["script", "style", "iframe", "object", "embed", "template", "noscript", "link", "meta", "title", "head", "svg", "math"]);

// Links are plain text-level navigation: web pages, mail and in-page anchors only.
export function isSafeUrl(url) {
  // Browsers ignore tabs, line breaks and leading control characters inside a scheme.
  // eslint-disable-next-line no-control-regex
  const s = String(url).replace(/[\u0000- \u007f-\u009f]+/g, "");
  const m = /^([a-zA-Z][a-zA-Z0-9+.-]*):/.exec(s);
  if (!m) return true;
  return ["http", "https", "mailto"].includes(m[1].toLowerCase());
}

const BAD_STYLE_VALUE = /url\s*\(|expression|javascript:|@import|behaviou?r|-moz-binding|\\/i;
const BAD_STYLE_PROP = /^(position|z-index|top|left|right|bottom|pointer-events|content)$/i;

export function cleanStyle(style) {
  const out = [];
  for (const decl of String(style).split(";")) {
    const i = decl.indexOf(":");
    if (i < 0) continue;
    const prop = decl.slice(0, i).trim();
    const value = decl.slice(i + 1).trim();
    if (!prop || !value || BAD_STYLE_PROP.test(prop) || BAD_STYLE_VALUE.test(value) || BAD_STYLE_VALUE.test(prop)) continue;
    out.push(`${prop}: ${value}`);
  }
  return out.join("; ");
}

// Returns a DocumentFragment built from `html`. The template parser is inert: nothing runs or loads
// before the nodes are cleaned.
export function sanitizeToFragment(html, doc = document) {
  const tpl = doc.createElement("template");
  tpl.innerHTML = html;
  clean(tpl.content);
  return tpl.content;
}

function clean(parent) {
  for (let node = parent.firstChild; node; ) {
    const next = node.nextSibling;
    if (node.nodeType === 1) {
      const tag = node.localName;
      if (DROP_WITH_CONTENT.has(tag)) {
        parent.removeChild(node);
      } else if (!ALLOWED_TAGS.has(tag)) {
        clean(node);
        while (node.firstChild) parent.insertBefore(node.firstChild, node);
        parent.removeChild(node);
      } else {
        for (const attr of Array.from(node.attributes)) {
          const name = attr.name.toLowerCase();
          if (!ALLOWED_ATTRS.has(name)) node.removeAttribute(attr.name);
          else if (name === "href" && !isSafeUrl(attr.value)) node.removeAttribute(attr.name);
          else if (name === "style") {
            const css = cleanStyle(attr.value);
            if (css) node.setAttribute("style", css);
            else node.removeAttribute("style");
          }
        }
        clean(node);
      }
    } else if (node.nodeType !== 3) {
      parent.removeChild(node);
    }
    node = next;
  }
}
