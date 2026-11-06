const KEY = "qurylys-project";
const EVENT = "qurylys-project-change";
let memory = "";
let memoryOverride = false;

export function getProjectSelection(): string {
  if (memoryOverride) return memory;
  try { return localStorage.getItem(KEY) ?? memory; } catch { return memory; }
}
export function setProjectSelection(id: string) {
  memory = id;
  try { localStorage.setItem(KEY, id); memoryOverride = false; } catch { memoryOverride = true; }
  window.dispatchEvent(new Event(EVENT));
}
export function subscribeProjectSelection(listener: () => void) {
  const storage = (event: StorageEvent) => {
    if (event.key === KEY || event.key === null) {
      memory = event.newValue ?? "";
      memoryOverride = false;
      listener();
    }
  };
  window.addEventListener(EVENT, listener);
  window.addEventListener("storage", storage);
  return () => {
    window.removeEventListener(EVENT, listener);
    window.removeEventListener("storage", storage);
  };
}
// Wait for browser storage before exposing any project to data consumers.
export const serverProjectSelection = (): null => null;
