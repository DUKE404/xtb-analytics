// Start aplikacji, nawigacja i ładowanie ekranów.

import * as api from "./api.js";
import { renderScreen } from "./blocks.js";
import { aiView, errorNote, resetChat, importView, loginView, manualView, mappingView, moreView, periodLabel, settingsView, viewSheet } from "./client.js";
import { el, fmtDate, scrollHints } from "./format.js";

const $ = (id) => document.getElementById(id);
const main = $("main"), sync = $("sync"), noticeBox = $("notice"), tabsEl = $("tabs"), subnav = $("subnav"), barTitle = $("bar-title"), barMeta = $("bar-meta");

const ICONS = {
  home: "M4 11.5 12 5l8 6.5M6.5 10v9h11v-9",
  chart: "M4 19h16M7 16v-5M12 16V7M17 16v-8",
  shield: "M12 4l7 2.5v5c0 4.2-2.9 7.3-7 8.5-4.1-1.2-7-4.3-7-8.5v-5L12 4z",
  dice: "M5 5h14v14H5zM9 9h.01M15 15h.01M15 9h.01M9 15h.01M12 12h.01",
  more: "M6 12h.01M12 12h.01M18 12h.01",
  fund: "M4 19h16M6 19V10M10 19V6M14 19v-7M18 19V8M4 6l4 2 4-4 4 3 4-2",
  companies: "M4 20V9l6-4v15M10 20V11l10-4v13M3 20h18M13.5 13h3M13.5 16.5h3",
  sim: "M5 5h14v14H5zM9 9h.01M15 15h.01M12 12h.01M15 9h.01M9 15h.01",
  trader: "M4 17l5-5 3.5 3.5L20 8M15 8h5v5",
  tax: "M7 4h10v16l-2.5-1.5L12 20l-2.5-1.5L7 20zM10 9h4M10 13h4",
  ai: "M12 4v2.5M12 17.5V20M4 12h2.5M17.5 12H20M9 9h6v6H9z",
  import: "M12 4v10M8 10l4 4 4-4M5 19h14",
  settings: "M5 8h9M18 8h1M5 16h1M10 16h9M16 6v4M8 14v4",
  markets: "M4 19h16M4 15l4-5 4 3 4-6 4 4M17 7h3v3",
};
const PERIOD_SHORT = { "": "Całość", ytd: "YTD", "12m": "12M", "24m": "24M", "36m": "3L" };
const CLIENT_SCREENS = new Set(["import", "mapping", "settings", "ai", "manual"]);
const screenParams = new Map();   // parametry kontrolek zapamiętane per ekran
let loadToken = 0;
let noPeriod = false;              // dział niezależny od okresu analizy (np. Rynki) - bez paska okresu

/** Działy z serwera; ekrany oznaczone "needs" pokazują się tylko, gdy mają sens (np. CFD tylko przy pozycjach CFD). */
function sections() {
  const nav = api.state.health.nav;
  const s = api.state.session || {};
  const ok = (scr) => scr.needs !== "cfd" || (s.has_cfd && !s.exclude_cfd);
  const trim = (list) => list.map((sec) => ({ ...sec, screens: (sec.screens || []).filter(ok) }));
  const tabs = trim(nav.tabs), more = trim(nav.more);
  return { tabs, more, all: [...tabs, ...more] };
}

// adresy sprzed uproszczenia nawigacji (zapisane zakładki, skróty na ekranie głównym)
const MOVED_SECTIONS = { fund: ["perf", ""], settings: ["import", "settings"] };
const MOVED_SCREENS = { "fund-tearsheet": "perf-summary" };

function parseRoute() {
  const [sec, scr, arg] = location.hash.replace(/^#\/?/, "").split("/");
  let value = "";
  try { value = decodeURIComponent(arg || ""); } catch { /* uszkodzony adres */ }
  return { sec: sec || "", scr: scr || "", arg: value };
}

/** Przejście z treści ekranu: adres "dział/ekran" i opcjonalne ustawienia kontrolek tego ekranu. */
function follow(to, params = null) {
  const [sec, scr = ""] = to.split("/");
  if (params) screenParams.set(scr, { ...(screenParams.get(scr) || {}), ...params });
  go(sec, scr);
}

function go(sec, scr = "") {
  const target = `#/${sec}${scr ? "/" + scr : ""}`;
  if (location.hash === target) route(); else location.hash = target;
}

function icon(name) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24");
  s.setAttribute("aria-hidden", "true");
  const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
  p.setAttribute("d", ICONS[name] || ICONS.more);
  if (name === "dice" || name === "more") p.setAttribute("stroke-width", name === "more" ? 2.6 : 1.6);
  s.append(p);
  return s;
}

/** Telefon: 4 działy + "Więcej" na dole. Szeroki ekran: te same przyciski jako boczny panel, a działy
 *  z "Więcej" (klasa .extra) są w nim widoczne od razu. */
function drawTabs(activeId, sectionId = activeId) {
  const { tabs, more } = sections();
  const items = [...tabs.map((t) => ({ id: t.id, label: t.label, icon: t.icon })), { id: "more", label: "Więcej", icon: "more" },
    ...more.map((t) => ({ id: t.id, label: t.label, icon: t.id, extra: true }))];
  const groupOf = Object.fromEntries(more.map((t) => [t.id, t.group || ""]));
  let lastGroup = null;
  tabsEl.replaceChildren(...items.flatMap((t) => {
    const current = t.extra ? t.id === sectionId : t.id === activeId;
    const b = el("button", { type: "button", class: t.extra ? "extra" : (t.id === "more" ? "more" : null), "aria-current": current ? "page" : null },
      icon(t.icon), el("span", {}, t.label));
    b.addEventListener("click", () => go(t.id));
    // na komputerze działy z „Więcej” są pogrupowane (Rynek / Analizy / Konto)
    const g = t.extra ? groupOf[t.id] : null;
    if (g && g !== lastGroup) { lastGroup = g; return [el("p", { class: "tabs-group", "aria-hidden": "true" }, g), b]; }
    return [b];
  }));
  tabsEl.hidden = false;
}

/** Pasek okresu analizy: zawsze widoczny nad treścią, jedno dotknięcie przelicza wszystkie ekrany. */
function drawViewbar() {
  const bar = $("viewbar");
  const s = api.state.session;
  if (!s || !s.since_choices || noPeriod || api.state.stale) { bar.hidden = true; return; }
  const custom = !!s.until || (!!s.since && !(s.since in PERIOD_SHORT));
  const apply = async (view, btn) => {
    bar.querySelectorAll("button").forEach((b) => { b.disabled = true; });
    btn.classList.add("busy");
    try { await api.setView(view); reloadAll(); } catch (err) { main.prepend(errorNote(err)); drawViewbar(); }
  };
  const chips = s.since_choices.map((o) => {
    const b = el("button", { type: "button", "aria-pressed": !custom && s.since === o.value ? "true" : "false", title: o.label },
      PERIOD_SHORT[o.value] ?? o.label);
    b.addEventListener("click", () => apply({ since: o.value, until: "" }, b));
    return b;
  });
  const range = el("button", { type: "button", class: "range", "aria-pressed": custom ? "true" : "false" }, custom ? periodLabel(s) : "Zakres dat…");
  range.addEventListener("click", () => viewSheet(reloadAll, { custom: true }));
  const extra = [];
  if (s.has_cfd) {
    const cfd = el("button", { type: "button", class: "opt", "aria-pressed": s.exclude_cfd ? "true" : "false" }, "Bez CFD");
    cfd.addEventListener("click", () => apply({ exclude_cfd: !s.exclude_cfd }, cfd));
    extra.push(cfd);
  }
  bar.replaceChildren(el("span", { class: "viewbar-label" }, "Okres"), ...chips, range, ...extra);
  bar.hidden = false;
  scrollHints(bar);
}

function drawSubnav(section, activeScreen) {
  const all = section?.screens || [];
  const card = all.find((s) => s.id === activeScreen && s.hidden);
  const list = all.filter((s) => !s.hidden);
  if (card) {                                   // karta otwarta z listy: zamiast pod-zakładek droga powrotna
    const back = el("button", { type: "button", class: "back" }, section.label);
    back.addEventListener("click", () => { if (cameFrom) history.back(); else go(section.id); });
    subnav.replaceChildren(back);
    subnav.hidden = false;
    return;
  }
  if (list.length < 2) { subnav.hidden = true; subnav.replaceChildren(); return; }
  subnav.replaceChildren(...list.map((s) => {
    const b = el("button", { type: "button", "aria-current": s.id === activeScreen ? "page" : null }, s.label);
    b.addEventListener("click", () => go(section.id, s.id));
    return b;
  }));
  subnav.hidden = false;
  const cur = subnav.querySelector('[aria-current="page"]');
  if (cur && cur.scrollIntoView) cur.scrollIntoView({ block: "nearest", inline: "center" });
  scrollHints(subnav);
}

function drawBar(titleText) {
  barTitle.textContent = titleText;
  document.title = `${titleText} – XTB Analytics`;
  const s = api.state.session;
  barMeta.replaceChildren();
  if (!s) return;
  drawViewbar();
  const accounts = s.accounts || [];
  const chosen = accounts.filter((a) => a.selected).length;
  const what = [accounts.length > 1 ? `${chosen} z ${accounts.length} rachunków` : null, s.base,
    s.exclude_cfd ? "bez CFD" : null, noPeriod ? null : periodLabel(s) || null].filter(Boolean).join(" · ");
  const pick = el("button", { class: "view-btn", type: "button", "aria-label": `Widok portfela: ${what}` }, what);
  pick.addEventListener("click", () => viewSheet(reloadAll));
  pick.disabled = !!api.state.stale;
  barMeta.append(pick, el("div", { class: s.is_demo ? "demo" : null }, s.is_demo ? "dane przykładowe"
    : s.report_date && String(s.report_date).slice(0, 10) < String(s.as_of).slice(0, 10)
      ? `wycena ${fmtDate(s.as_of).slice(0, 5)} · skład z ${fmtDate(s.report_date).slice(0, 5)}` : `stan na ${fmtDate(s.as_of)}`));
}

function skeleton() {
  return el("div", { class: "screen skeleton", "aria-busy": "true" }, el("div"), el("div"), el("div"), el("div"), el("div"), el("div"));
}

function show(node) {
  main.replaceChildren(node);
  main.classList.remove("is-loading");
}

const calm = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : { matches: true };

/** Nowy ekran z krótkim przenikaniem (View Transitions), gdy przeglądarka je zna i użytkownik nie ogranicza ruchu.
 *  Fokus: jeśli element z fokusem zniknął razem ze starym ekranem, fokus trafia na <main>, żeby czytnik ekranu
 *  i klawiatura nie zostały w próżni. */
function showScreen(node, token, y = 0) {
  const swap = () => { if (token === loadToken) { show(node); window.scrollTo(0, y); } };
  const refocus = () => {
    if (!document.activeElement || document.activeElement === document.body || !document.activeElement.isConnected) {
      main.focus({ preventScroll: true });
    }
  };
  if (!document.startViewTransition || calm.matches || document.hidden) {
    swap();
    refocus();
    return;
  }
  const root = document.documentElement;
  root.dataset.transition = "1";          // trwa przejście (testy czekają, aż się skończy)
  document.startViewTransition(swap).finished.finally(() => { delete root.dataset.transition; refocus(); });
}

function showLogin() {
  notice();
  ++loadToken;
  api.state.stale = null;
  delete document.documentElement.dataset.stale;
  syncState();
  tabsEl.hidden = true;
  subnav.hidden = true;
  const vb = document.getElementById("viewbar");
  if (vb) vb.hidden = true;
  drawBar("XTB Analytics");
  show(loginView(({ moved } = {}) => { if (moved) location.hash = "#/import"; start(); }));
}

function reloadAll() {
  screenParams.clear();
  shownAt = 0;
  resetChat();        // inne dane = nowa rozmowa
  route();
}

/** `arg`: symbol na karcie pozycji. `soft`: odświeżenie w tle - stary widok zostaje, także gdy zapytanie się nie uda.
 *  `y`: miejsce przewinięcia przy powrocie do ekranu. */
async function loadServerScreen(name, { arg = "", soft = false, y: restore = 0 } = {}) {
  const token = ++loadToken;
  const key = arg ? `${name}/${arg}` : name;
  const had = main.querySelector(".screen:not(.skeleton):not(.waiting)") && main.dataset.screen === key;
  if (had) { if (!soft) main.classList.add("is-loading"); } else show(skeleton());   // przy zmianie parametrów trzymamy poprzedni widok
  main.dataset.screen = key;
  try {
    const payload = await api.screen(name, arg ? { symbol: arg } : screenParams.get(name) || {});
    if (token !== loadToken) return;
    if (soft && had && busy()) {                 // użytkownik coś wpisuje: nie podmieniaj ekranu, tylko daj znać
      return syncState(null, "Są nowsze dane", { label: "Pokaż", run: () => { syncState(); loadServerScreen(name, { arg }); } });
    }
    shownAt = payload.savedAt || Date.now();
    behind = !!payload.savedAt;
    if (arg && payload.title) barTitle.textContent = payload.title;
    if (payload.savedAt && !api.state.stale) {     // połączenie zniknęło w trakcie pracy: kopia i ponowienie przy najbliższej okazji
      syncState(payload.savedAt, navigator.onLine === false ? "Brak sieci" : "Brak połączenia z serwerem");
    } else if (payload.savedAt) syncState(payload.savedAt);
    else if (!api.state.stale) syncState();
    const y = had ? window.scrollY : restore;
    (had ? (n) => show(n) : (n) => showScreen(n, token, y))(renderScreen(payload, {
      onParams: (patch) => {
        screenParams.set(name, { ...(screenParams.get(name) || {}), ...patch });
        loadServerScreen(name);
      },
      onLive: (path) => api.live(path),
      onGo: follow,
      onDownload: async (path, filename, btn) => {
        btn.disabled = true;
        try { await api.download(path, filename); } catch (err) { btn.after(errorNote(err)); } finally { btn.disabled = false; }
      },
    }));
    drawBar(barTitle.textContent);
    if (had) window.scrollTo(0, y);
  } catch (err) {
    if (token !== loadToken) return;
    if (err.status === 401) return showLogin();
    if (err.code === "not_ready") return show(waiting(err.message));
    if (soft && had && api.isTransient(err)) { behind = true; return syncState(shownAt, "Nie udało się odświeżyć"); }
    if (err.code === "no_screen") {
      // ekran zniknął po wdrożeniu nowej wersji: przeładuj aplikację albo wróć na Przegląd
      if (await api.newerBuild()) return location.reload();
      return go("overview");
    }
    const retry = el("button", { class: "btn quiet", type: "button" }, "Spróbuj ponownie");
    retry.addEventListener("click", () => loadServerScreen(name, { arg }));
    show(el("div", { class: "screen" }, errorNote(err), retry));
  }
}

// ---- miejsce w historii: powrót z karty pozycji ma trafić w to samo miejsce listy
if ("scrollRestoration" in history) history.scrollRestoration = "manual";
const scrolls = new Map();
let entry = 0, lastEntry = 0, cameFrom = false;

function onHashChange() {
  scrolls.set(entry, window.scrollY);
  const back = typeof history.state?.n === "number";          // wpis już odwiedzony = „wstecz” albo „dalej”
  cameFrom = !back;
  if (!back) history.replaceState({ n: ++lastEntry }, "");
  entry = history.state.n;
  route({ y: back ? scrolls.get(entry) || 0 : 0 });
}

function route({ y = 0, soft = false } = {}) {
  if (!api.state.health || !api.state.session) return;
  const { tabs, more, all } = sections();
  let { sec, scr, arg } = parseRoute();
  ++loadToken;
  if (MOVED_SECTIONS[sec]) { scr = scr || MOVED_SECTIONS[sec][1]; sec = MOVED_SECTIONS[sec][0]; }
  if (MOVED_SCREENS[scr]) scr = MOVED_SCREENS[scr];
  if (scr && !all.find((s) => s.id === sec && (s.screens || []).some((x) => x.id === scr))) {
    const home = all.find((s) => (s.screens || []).some((x) => x.id === scr));      // ekran przeniesiony do innego działu
    if (home) sec = home.id;
  }

  noPeriod = sec === "more";
  main.toggleAttribute("data-noperiod", noPeriod);
  if (sec === "more") {
    drawTabs("more");
    drawSubnav(null);
    drawBar("Więcej");
    main.dataset.screen = "more";
    show(moreView(more, (id) => go(id), icon));
    window.scrollTo(0, 0);
    return;
  }
  let section = all.find((s) => s.id === sec);
  if (!section) { section = tabs[0]; sec = section.id; scr = ""; }
  const screens = section.screens || [{ id: section.id, label: section.label }];
  const screen = screens.find((s) => s.id === scr) || screens[0];
  noPeriod = !!(section.noperiod || screen.noperiod);
  main.toggleAttribute("data-noperiod", noPeriod);
  if (!screen.hidden) arg = "";
  const inMore = more.includes(section);
  drawTabs(inMore ? "more" : section.id, section.id);
  drawSubnav(section, screen.id);
  if (!soft || !arg) drawBar(section.label);

  if (CLIENT_SCREENS.has(screen.id)) {
    main.dataset.screen = screen.id;
    if (api.state.stale) return show(waiting("Ten ekran wymaga połączenia z serwerem."));
    const view = screen.id === "import" ? importView(route, reloadAll)
      : screen.id === "manual" ? manualView(reloadAll, () => go("import", "import"))
      : screen.id === "mapping" ? mappingView(reloadAll)
        : screen.id === "ai" ? aiView() : settingsView(reloadAll, showLogin);
    show(view);
    drawBar(section.label);
    window.scrollTo(0, 0);
    return;
  }
  loadServerScreen(screen.id, { arg, soft, y });
}

// ---- pasek stanu: kopia z telefonu, brak sieci, nowa wersja

function stamp(ms) {
  const d = new Date(ms);
  const time = d.toLocaleTimeString("pl-PL", { hour: "2-digit", minute: "2-digit" });
  const same = d.toDateString() === new Date().toDateString();
  return same ? `z dziś, ${time}` : `z ${d.toLocaleDateString("pl-PL", { day: "2-digit", month: "2-digit" })}, ${time}`;
}

/** `at`: z kiedy są pokazane liczby; `problem`: dlaczego nie są świeższe (wtedy jest też przycisk ponowienia). */
function syncState(at = null, problem = "", action = null) {
  if (!at && !problem) { sync.hidden = true; sync.replaceChildren(); return; }
  if (api.state.stale) api.state.stale.at = at || api.state.stale.at;
  const offline = navigator.onLine === false;
  const text = problem || (offline ? "Brak sieci" : api.state.stale?.error || "Łączę z serwerem");
  const failed = !!problem || offline || !!api.state.stale?.error;
  const parts = [failed ? null : el("span", { class: "pulse" }), at ? `${text} · dane ${stamp(at)}` : text];
  if (failed && !offline) {
    const btn = el("button", { type: "button", class: "link-btn" }, action?.label || "Ponów");
    btn.addEventListener("click", action?.run || (() => (api.state.stale ? connect() : refresh())));
    parts.push(btn);
  }
  sync.replaceChildren(...parts.filter(Boolean));
  sync.toggleAttribute("data-offline", offline);
  sync.hidden = false;
}

/** Zastępuje ekran, którego nie da się jeszcze pokazać; gdy serwer odpowie, `route()` narysuje właściwy. */
function waiting(text) {
  return el("div", { class: "screen waiting" }, el("section", { class: "statement" }, el("p", {}, text),
    el("p", { class: "sub" }, navigator.onLine === false ? "Pojawi się, gdy telefon odzyska sieć." : "Pojawi się za chwilę, gdy serwer odpowie.")));
}

/** Użytkownik coś wpisuje albo ma otwarty arkusz: nie wolno mu teraz podmienić ani przeładować ekranu. */
function busy() {
  if (document.querySelector("dialog[open]")) return true;
  const a = document.activeElement;
  if (a && main.contains(a) && /^(INPUT|SELECT|TEXTAREA)$/.test(a.tagName)) return true;
  return [...main.querySelectorAll("input:not([type=range]):not([type=checkbox]), textarea:not([readonly])")].some((i) => i.type !== "file" && i.value !== i.defaultValue);
}

const LIVE_SCREENS = new Set(["overview", "companies-list", "position", "markets-quotes"]);
const FRESH_MS = 5 * 60 * 1000, SESSION_MS = 3 * 3600 * 1000;
let shownAt = 0, refreshing = false;
let behind = false;             // na ekranie są starsze liczby niż powinny: „Ponów” ma pobrać je zawsze

/** Powrót do otwartej aplikacji: nowa wersja, wycena z nowego dnia albo świeższe notowania - bez gubienia wpisanych danych. */
async function refresh() {
  if (!api.state.health || !api.state.session || api.state.stale || refreshing) return;
  if (navigator.onLine !== false && !behind && sync.hasAttribute("data-offline")) syncState();        // sieć wróciła, a ekran jest aktualny
  if (busy()) return;
  refreshing = true;
  try {
    if (await api.newerBuild()) {
      if (!busy()) return location.reload();
      return syncState(null, "Jest nowa wersja aplikacji", { label: "Odśwież", run: () => location.reload() });
    }
    const born = api.state.createdAt;
    const old = Date.now() - born > SESSION_MS || new Date(born).toDateString() !== new Date().toDateString();
    const cur = (main.dataset.screen || "").split("/")[0];
    if (!old && !behind && (Date.now() - shownAt < FRESH_MS || !LIVE_SCREENS.has(cur))) return syncState();
    if (old && !api.state.preview) await api.createSession();
    syncState();
    if (busy() || CLIENT_SCREENS.has(cur)) return;
    route({ y: window.scrollY, soft: true });
  } catch (err) {
    if (err.status === 401) return showLogin();
    syncState(shownAt || api.state.createdAt, "Nie udało się odświeżyć");
  } finally { refreshing = false; }
}

function bootMessage(text, sub = "") {
  show(el("div", { class: "boot" }, el("p", { class: "boot-line" }, el("span", { class: "pulse" }), text), sub ? el("p", { class: "boot-sub" }, sub) : null));
}

/** Serwer odpowiada i portfel jest policzony: koniec z kopią, ekran rysuje się z aktualnych danych. */
function live() {
  notice();
  delete document.documentElement.dataset.stale;
  syncState();
  route({ y: window.scrollY, soft: true });
}

async function start() {
  if (!api.state.stale) bootMessage("Przeliczam portfel…", "Odtwarzam historię dzień po dniu i liczę ryzyko.");
  let err = null;
  // zerwane połączenie (np. telefon uśpił kartę podczas budzenia serwera) - spróbuj jeszcze dwa razy
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      await api.createSession();
      err = null;
      break;
    } catch (e) {
      err = e;
      if (e.status === 401) return showLogin();
      if (!api.isTransient(e)) break;
      if (!api.state.stale) bootMessage("Ponawiam połączenie…", "Serwer albo sieć chwilowo nie odpowiada.");
      try { await api.waitForServer(() => {}); } catch { break; }
    }
  }
  if (!err) return live();
  if (api.state.stale && api.isTransient(err)) return disconnected(err);
  const retry = el("button", { class: "btn quiet", type: "button" }, "Spróbuj ponownie");
  retry.addEventListener("click", () => { notice(); start(); });
  if (api.state.mode === "upload" && !api.isTransient(err)) {
    // zapisanego eksportu nie da się przeliczyć - pokaż na razie dane przykładowe, ale nie zmieniaj zapisanego
    // trybu: pliki zostają w sejfie i przy następnym starcie aplikacja znów spróbuje je wczytać
    let shown = false;
    try { await api.previewDemo(); shown = true; } catch { /* obsłużone niżej */ }
    if (shown) {
      delete document.documentElement.dataset.stale;
      syncState();
      route();
      notice(el("div", {}, errorNote(new Error(`Nie udało się przeliczyć Twojego portfela: ${err.message}\nNa razie pokazuję dane przykładowe. Twoje pliki są dalej w sejfie.`)), retry));
      return;
    }
  }
  if (api.state.stale) return disconnected(err);          // zostaje ostatni znany portfel, z przyciskiem ponowienia
  syncState();
  show(el("div", { class: "screen" }, errorNote(err), retry));
}

/** Komunikat nad ekranem, który zostaje przy przechodzeniu między ekranami; bez argumentu znika. */
function notice(node = null) {
  noticeBox.replaceChildren(...(node ? [node] : []));
}

function disconnected(err) {
  api.state.stale.error = api.isTransient(err) ? "Serwer nie odpowiada" : "Nie udało się połączyć";
  syncState(api.state.stale.at);
}

async function boot() {
  if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost" || location.hostname === "127.0.0.1")) {
    navigator.serviceWorker.register("/sw.js").catch(() => { /* aplikacja działa także bez trybu offline */ });
  }
  if (!boot.wired) {
    entry = typeof history.state?.n === "number" ? history.state.n : 0;
    lastEntry = Math.max(entry, Number(sessionStorage.getItem("xtba-entry")) || 0);
    history.replaceState({ n: entry }, "");
    window.addEventListener("hashchange", onHashChange);
    window.addEventListener("pagehide", () => { try { sessionStorage.setItem("xtba-entry", String(lastEntry)); } catch { /* nic */ } });
    window.addEventListener("online", () => { if (api.state.stale) connect(); else refresh(); });
    window.addEventListener("offline", () => syncState(api.state.stale?.at || shownAt || null, api.state.stale ? "" : "Brak sieci"));
    // „Ustaw jako okres analiz” pod przybliżonym wykresem: zakres z wykresu staje się okresem wszystkich analiz
    main.addEventListener("chart-period", async (evt) => {
      const btn = evt.target.querySelector?.(".as-period");
      if (btn) { btn.disabled = true; btn.textContent = "Przeliczam…"; }
      try { await api.setView({ since: evt.detail.since, until: evt.detail.until }); reloadAll(); }
      catch (err) { main.prepend(errorNote(err)); if (btn) { btn.disabled = false; btn.textContent = "Ustaw jako okres analiz"; } }
    });
    // aplikacja z ekranu głównego bywa otwarta tygodniami: po powrocie do niej odśwież wersję, wycenę i notowania
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState !== "visible") return;
      if (api.state.stale) connect(); else refresh();
    });
    boot.wired = true;
  }
  // kopia z telefonu od razu na ekran; połączenie i przeliczenie idą w tle
  if (await api.openSnapshot()) {
    document.documentElement.dataset.stale = "1";
    syncState(api.state.stale.at);
    route();
  }
  return connect();
}

let connecting = false;

async function connect() {
  if (connecting) return;
  connecting = true;
  if (api.state.stale) { delete api.state.stale.error; syncState(api.state.stale.at); }
  try { await reach(); } finally { connecting = false; }
}

async function reach() {
  const known = api.state.stale ? api.state.health?.build : null;
  try {
    await api.waitForServer((sec) => {
      if (!api.state.stale && sec >= 3) bootMessage("Budzę serwer…", `Darmowa instancja zasypia po kwadransie bezczynności. Zwykle wstaje w niecałą minutę (${sec} s).`);
    });
  } catch (err) {
    if (api.state.stale) return disconnected(err);
    const retry = el("button", { class: "btn quiet", type: "button" }, "Spróbuj ponownie");
    retry.addEventListener("click", () => { bootMessage("Łączę z serwerem…"); connect(); });
    show(el("div", { class: "screen" }, el("div", { style: "height:22vh" }), errorNote(err), retry));
    return;
  }
  if (known && known !== api.state.health.build) {
    // serwer ma nowszą wersję niż ta, z której pochodzi kopia: usuń kopię i wczytaj nową aplikację
    await api.dropSnapshot();
    return location.reload();
  }
  let ok = false;
  try {
    ok = await api.restore();
  } catch (err) {
    if (err.code === "vault_key") return showLogin();
    if (api.state.stale) return disconnected(err);
    const retry = el("button", { class: "btn quiet", type: "button" }, "Spróbuj ponownie");
    retry.addEventListener("click", () => { bootMessage("Łączę z serwerem…"); connect(); });
    show(el("div", { class: "screen" }, el("div", { style: "height:22vh" }), errorNote(err), retry));
    return;
  }
  if (!ok) return showLogin();
  await start();
}

boot();
