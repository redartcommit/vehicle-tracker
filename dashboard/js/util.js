// Small helpers used all over the page.

export const $ = (id) => document.getElementById(id);
export const fmt = (v, dec = 0) =>
  v == null || isNaN(v) ? "—" : Number(v).toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec });
const shown = new WeakMap();
export function tween(el, to, dec = 0) {
  // count a number up or down to its new value
  if (to == null || isNaN(to)) {
    el.textContent = "—";
    shown.delete(el);
    return;
  }
  const from = shown.get(el) ?? to,
    t0 = performance.now();
  shown.set(el, to);
  if (from === to) {
    el.textContent = fmt(to, dec);
    return;
  }
  const step = (t) => {
    const k = Math.min(1, (t - t0) / 700),
      e = 1 - Math.pow(1 - k, 3);
    el.textContent = fmt(from + (to - from) * e, dec);
    if (k < 1 && shown.get(el) === to) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
export function ago(sec) {
  if (sec < 60) return "just now";
  if (sec < 3600) return Math.round(sec / 60) + " min ago";
  if (sec < 86400) return Math.round(sec / 3600) + " hr ago";
  return Math.round(sec / 86400) + " days ago";
}
export function toast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.add("on");
  clearTimeout(toast.t);
  toast.t = setTimeout(() => t.classList.remove("on"), 2600);
}
export const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]); // names come from the API: never trust them as HTML
export const ageOf = (s) => (Date.now() - new Date(s.time).getTime()) / 1000;
export const dateTime = (d) => new Date(d).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
// A time as short as it can be: "2:51 PM" today, "Dec 19, 2:51 PM" before that.
export const clock = (d) =>
  new Date(d).toDateString() === new Date().toDateString()
    ? new Date(d).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" })
    : dateTime(d);
export const pct = (v, m) => (v == null ? 0 : Math.max(0, Math.min(1, (v - m.min) / (m.max - m.min))));

// The outline car. It stands in wherever the 3D car can't be drawn.
export const LINE_ART = `<svg viewBox="0 0 400 150" fill="none" stroke-linecap="round" stroke-linejoin="round">
  <defs><filter id="soft"><feGaussianBlur stdDeviation="3"/></filter></defs>
  <g stroke="#f5f4f1" stroke-width="2.4">
    <path d="M18 104c0-13 8-20 30-24l56-11c26-22 52-31 88-31h46c30 0 56 10 80 31l40 8c18 4 26 10 26 23v6h-32a27 27 0 0 0-54 0H120a27 27 0 0 0-54 0H18z" fill="#221f1b"/>
    <path d="M122 70c20-17 42-24 70-24h44c22 0 42 7 60 23z" fill="#171513" stroke="#9c9890"/><path d="M206 46v24" stroke="#9c9890"/>
    <circle cx="93" cy="110" r="21" fill="#171513"/><circle cx="93" cy="110" r="9" stroke="#feae0f"/><circle cx="325" cy="110" r="21" fill="#171513"/><circle cx="325" cy="110" r="9" stroke="#feae0f"/>
    <path d="M134 92h132" stroke="#716f67"/>
  </g>
  <path d="M356 84l24 4" stroke="#feae0f" stroke-width="9" filter="url(#soft)" opacity=".8"/><path d="M356 84l24 4" stroke="#fff" stroke-width="3"/>
  <path d="M20 96l14-3" stroke="#ee2b35" stroke-width="9" filter="url(#soft)" opacity=".7"/><path d="M20 96l14-3" stroke="#ee2b35" stroke-width="3"/>
</svg>`;
