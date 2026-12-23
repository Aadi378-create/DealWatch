// Browser data refreshes are permitted only in the visible, focused window
// while the user is active. Firebase's own authentication lifecycle is separate.
const IDLE_MS = 60_000;
let lastActivity = Date.now();
let focused = typeof document.hasFocus !== "function" || document.hasFocus();
const visibleFocused = () => focused && !document.hidden &&
  (typeof document.hasFocus !== "function" || document.hasFocus());
export const isForeground = () => visibleFocused() && Date.now() - lastActivity < IDLE_MS;
let active = isForeground();
const subscribers = new Set();
export function onForeground(callback) {
  subscribers.add(callback);
  return () => subscribers.delete(callback);
}
function reevaluate(event) {
  const wasActive = active && isForeground();
  if (event.type === "blur") focused = false;
  else if (event.type === "focus") focused = true;
  else if (event.type === "visibilitychange" && typeof document.hasFocus === "function")
    focused = document.hasFocus();
  if (visibleFocused() && event.type !== "blur") lastActivity = Date.now();
  active = isForeground();
  if (active && !wasActive) subscribers.forEach(callback => callback());
}
for (const type of ["visibilitychange","pointerdown","pointermove","keydown","touchstart","touchmove","wheel","input"])
  document.addEventListener(type, reevaluate, { passive:true, capture:true });
for (const type of ["focus","blur"]) window.addEventListener(type, reevaluate);
