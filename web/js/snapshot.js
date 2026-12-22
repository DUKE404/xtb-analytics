// Ostatnio oglądane ekrany zapisane w telefonie: aplikacja pokazuje je od razu, zanim serwer się obudzi, i bez sieci.
// Zapis jest zaszyfrowany tym samym nieeksportowalnym kluczem co sejf konta (vault.js) i nigdy nie trafia na serwer.
// Zmiana danych albo widoku portfela unieważnia całość; wylogowanie usuwa ją z urządzenia.

import { keyring, open, seal } from "./vault.js";

const DB = "xtb-analytics-snapshot", STORE = "s";
let epoch = 0;          // zapis rozpoczęty przed unieważnieniem nie może wrócić po nim

function db() {
  return new Promise((resolve, reject) => {
    if (!("indexedDB" in self)) return reject(new Error("Brak IndexedDB"));
    const req = indexedDB.open(DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE);
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function run(mode, fn) {
  const d = await db();
  try {
    return await new Promise((resolve, reject) => {
      const t = d.transaction(STORE, mode);
      const r = fn(t.objectStore(STORE));
      t.oncomplete = () => resolve(r?.result);
      t.onerror = t.onabort = () => reject(t.error);
    });
  } finally { d.close(); }
}

const id = (key) => `snap:${keyring.username}:${key}`;

/** Znacznik chwili: zapis odpowiedzi na zapytanie wysłane przed unieważnieniem kopii jest pomijany. */
export const mark = () => epoch;

/** Zapisuje obiekt (JSON) pod kluczem. Kopia jest dodatkiem: błąd zapisu niczego nie przerywa. */
export async function save(key, value, mine = epoch) {
  if (!keyring.ready || mine !== epoch) return;
  try {
    const name = id(key);
    const sealed = await seal(keyring.key, name, { at: Date.now(), value });
    await run("readwrite", (s) => { if (mine === epoch) s.put(sealed, name); });
  } catch { /* tryb prywatny, brak miejsca */ }
}

/** {at, value} albo null, gdy kopii nie ma lub nie da się jej otworzyć kluczem tego konta. */
export async function load(key) {
  if (!keyring.ready) return null;
  try {
    const name = id(key);
    const item = await run("readonly", (s) => s.get(name));
    return item ? (await open(keyring.key, name, item)).meta : null;
  } catch { return null; }
}

export async function clear() {
  epoch++;
  try { await run("readwrite", (s) => s.clear()); } catch { /* nic */ }
}
