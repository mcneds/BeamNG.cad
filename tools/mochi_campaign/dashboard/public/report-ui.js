const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
const field = id => document.getElementById(id);
const when = iso => new Date(iso).toLocaleString(undefined, {dateStyle:"medium", timeStyle:"short"});
const num = n => Number(n).toLocaleString(undefined, {maximumFractionDigits:2});
function countedProgress(label, count, total) {
  const known = Number.isSafeInteger(total) && total > 0;
  const caption = label + " · " + num(count) + (known ? " of " + num(total) : "");
  const box = el("div", null, "counted-progress");
  box.append(el("p", caption));
  if (known && Number.isSafeInteger(count) && count >= 0 && count <= total) {
    const bar = el("progress");
    bar.max = total;
    bar.value = count;
    bar.setAttribute("aria-label", label);
    bar.setAttribute("aria-valuetext", count + " of " + total);
    box.append(bar);
  }
  return box;
}
export { el, field, when, num, countedProgress };
