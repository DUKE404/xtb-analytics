// Portfel z XTB Analytics na ekranie głównym: wartość, zmiana dnia, wynik i kafle pozycji.
// Skład przychodzi tekstem z aplikacji (Udostępnij albo wklej); ceny i kursy widżet pobiera z publicznych notowań aplikacji.
const M = Modifier, { Normal, Medium, SemiBold, Bold } = FontWeight, middle = Alignment.CenterVertically, gap = Arrangement.spacedBy;
const K = { ground: ColorProvider("#FFBFDC", "#3E162B"), ink: ColorProvider("#331123", "#FFECF4"), soft: ColorProvider("#66364E", "#CFB4C0"), muted: ColorProvider("#6C3A53", "#BE9FAE"), box: ColorProvider("#FFA3CF", "#53223B"), line: ColorProvider("#A7748C", "#876777"), accent: ColorProvider("#800953", "#FFA9D2"), onAccent: ColorProvider("#FFFFFF", "#3E162B"), track: ColorProvider("#D49AB5", "#6A4759") };
const APP = "https://xtb-analytics.onrender.com/", QUOTE = "https://finance.yahoo.com/quote/";
const API = "https://xtb-analytics.onrender.com/api/quotes?t=";
const STALE = 30 * 60000;
const MARKET = [["^GSPC", "S&P 500"], ["WIG20.WA", "WIG20"], ["USDPLN=X", "USD"]];   // dzień 1, zanim przyjdzie portfel

// SYSTEM. K: the colors. E = edge(ctx).
const edge = ctx => (ctx.width < 150 || ctx.height < 130 ? 16 : 20);
const say = (text, size, weight, color, m = M, more) => Text(String(text), m, { fontSize: size, fontWeight: weight, color, letterSpacing: 0, maxLines: 1, overflow: TextOverflow.Ellipsis, ...(more?.maxLines > 1 && size < 20 ? { lineHeight: size * 1.3 } : {}), ...more });
const label = (K, text, icon, m = M) => Row(m, { verticalAlignment: Alignment.CenterVertically, horizontalArrangement: Arrangement.spacedBy(6) }, icon ? Icon(icon, M.size(20), { tint: K.ink }) : null, say(text, 15, FontWeight.Normal, K.soft));
const heroSize = (value, room, most = 34) => [48, 34, 28].find(s => s <= most && [...String(value)].reduce((w, c) => w + (/[a-z .,:]/.test(c) ? 0.52 : c > '\u2E7F' ? 1 : 0.6), 0) * s <= room * 0.92) ?? 20;
const hero = (K, value, room, m = M, most = 34) => say(value, heroSize(value, room, most), FontWeight.Bold, K.ink, m, { maxLines: 2 });
const well = (K, m, ...kids) => Column(m.background(K.box, RoundedCornerShape(16)).padding({ horizontal: 14, vertical: 12 }), ...kids);
const disc = (icon, says, onClick, fill, ink, m = M, size = 40, enabled = true) => FilledIconButton(m.size(size), { onClick, enabled, colors: IconButtonDefaults.filledIconButtonColors({ containerColor: fill, contentColor: ink }) }, Icon(icon, M.size(20), { bold: true, contentDescription: says }));
const pill = (text, onClick, fill, ink, m = M, high = 40, icon, enabled = true) => Button(m.height(high), { onClick, enabled, shape: CircleShape, colors: ButtonDefaults.buttonColors({ containerColor: fill, contentColor: ink }), contentPadding: PaddingValues({ start: icon ? 12 : 14, end: icon ? 16 : 14 }) }, icon ? [Icon(icon, M.size(20), { bold: true }), Spacer(M.width(6))] : null, say(text, 15, FontWeight.SemiBold));
const textW = (t, s) => [...String(t)].reduce((w, c) => w + (/[A-ZŁŚŻŹĆŃÓĘĄ]/.test(c) ? 0.7 : /[0-9]/.test(c) ? 0.6 : /\s/.test(c) ? 0.3 : 0.55), 0) * s;
const fitSize = (t, room, sizes) => sizes.find(s => textW(t, s) <= room * 0.94) ?? sizes[sizes.length - 1];   // 1 linia: największy rozmiar, który się mieści
const fits = (room, pitch, ctx) => Math.max(1, Math.floor(room / (pitch * Math.min(ctx.fontScale, 1.2)) + (ctx.fontScale > 1 ? 0.15 : 0)));

// Tekst z aplikacji: XTBA1 PLN T=2026-12-17 K=1200 D=38255 FX=USD:3.64 AAPL*10*USD@250.1 CDR.WA*20@260.5
// K: stała część wartości (gotówka, wynik CFD), D: wpłaty netto, pozycja: symbol*mnożnik[*waluta]@cena z dnia składu.
const num = s => (s === "" || s == null ? NaN : Number(s));
function parse(text) {
  const words = String(text).trim().split(/\s+/), at = words.indexOf("XTBA1");
  if (at < 0) throw new Error("To nie jest tekst portfela");
  const snap = { base: "PLN", day: "", k: NaN, d: null, fx: {}, pos: [] };
  for (const w of words.slice(at + 1)) {
    let m;
    if (/^[A-Z]{3}$/.test(w)) snap.base = w;
    else if (w.startsWith("T=")) snap.day = w.slice(2, 12);
    else if (w.startsWith("K=")) snap.k = num(w.slice(2));
    else if (w.startsWith("D=")) snap.d = Number.isFinite(num(w.slice(2))) ? num(w.slice(2)) : null;
    else if (w.startsWith("FX=")) for (const p of w.slice(3).split(",")) { const [c, r] = p.split(":"); if (/^[A-Z]{3}$/.test(c) && num(r) > 0) snap.fx[c] = num(r); }
    else if ((m = /^([A-Za-z0-9.^=-]{1,24})\*(-?[\d.]+(?:e-?\d+)?)(?:\*([A-Z]{3}))?@([\d.]+(?:e-?\d+)?)$/.exec(w)) && num(m[2]) && num(m[4]) > 0 && snap.pos.length < 60)
      snap.pos.push({ t: m[1], m: num(m[2]), c: m[3] && m[3] !== snap.base ? m[3] : null, p0: num(m[4]) });
  }
  if (!Number.isFinite(snap.k)) throw new Error("Brak wartości portfela w tekście");
  return snap;
}

function figures(s, q) {
  const rate = c => { const r = c && q[c + s.base + "=X"]; return !c ? [1, 1] : r ? r : [s.fx[c] ?? 1, s.fx[c] ?? 1]; };
  let value = s.k, before = s.k, live = 0;
  const rows = s.pos.map(p => {
    const [x, xp] = rate(p.c), Q = q[p.t], v = p.m * (Q ? Q[0] : p.p0) * x, b = p.m * (Q ? Q[1] : p.p0) * xp;
    value += v; before += b; if (Q) live++;
    return { t: p.t, val: v, live: !!Q, pct: b ? (v - b) / Math.abs(b) * 100 : 0, w: Math.abs(p.m * p.p0 * (s.fx[p.c] ?? 1)) };
  }).sort((a, b) => b.w - a.w);
  return { value, change: value - before, pct: before ? (value - before) / before * 100 : 0, live: live > 0 || !s.pos.length, rows };
}
const short = t => t.replace(/^\^/, "").replace(/=X$/, "").split(".")[0].slice(0, 7);

widget = {
  initialState: { snap: null, q: {}, m: {}, at: 0, failed: 0 }, refreshMinutes: 15,
  leftOut: { small: ["refresh"], tall: ["refresh"] },
  async load(ctx) {
    const s = ctx.state.snap;
    if (s && !s.pos.length) return;
    const want = s ? [...new Set([...s.pos.map(p => p.t), ...s.pos.filter(p => p.c).map(p => p.c + s.base + "=X")])] : MARKET.map(([t]) => t);
    const r = await fetch(API + want.map(encodeURIComponent).join(","));   // 1 zapytanie: [cena, poprzednie zamknięcie]
    if (!r.ok) throw new Error("HTTP " + r.status);
    const got = Object.entries((await r.json())?.q || {}).filter(([t, v]) => want.includes(t) && Array.isArray(v) && v[0] > 0 && v[1] > 0);
    if (!got.length) throw new Error("Brak notowań");
    ctx.state[s ? "q" : "m"] = Object.fromEntries(got);
    ctx.state.at = ctx.now;
  },
  timeline(ctx) {   // wiek notowań w kolejnych godzinach, gdy telefon długo nie odświeża
    const at = ctx.state.at;
    return at ? [31, 60, 120, 180, 240, 360, 480, 720].map(m => ({ at: at + m * 60000, state: {} })).filter(e => e.at > ctx.now) : [];
  },
  actions: {
    async set(ctx, a) {
      ctx.state.snap = parse(a.text); ctx.state.q = {}; ctx.state.at = 0;
      try { await widget.load(ctx); ctx.state.failed = 0; } catch (e) { ctx.state.failed = (ctx.state.failed || 0) + 1; }
    },
    async refresh(ctx) { try { await widget.load(ctx); ctx.state.failed = 0; } catch (e) { ctx.state.failed = (ctx.state.failed || 0) + 1; } },
  },
  render(ctx) {
    const E = edge(ctx), W = ctx.width, H = ctx.height, f = ctx.size, small = f === "small", flat = H < 160 && W >= 250, side = f === "wide" && !flat, large = f === "large";
    const s = ctx.state.snap, root = x => Surface({ color: K.ground, contentColor: K.ink }, x), locale = ctx.locale || "pl-PL";
    const inner = W - 2 * E, roomH = H - 2 * E, d = inner < 120 ? 32 : 36, both = inner >= 150 && !small;
    const paste = disc("clipboard", "Wklej portfel", action("set"), s ? K.box : K.accent, s ? K.ink : K.onAccent, M, d);
    const refresh = disc("arrowClockwise", "Odśwież notowania", action("refresh"), K.box, K.ink, M, d);
    const top = Row(M.fillMaxWidth().height(40), { verticalAlignment: middle, horizontalArrangement: gap(6) }, label(K, "Portfel", null, M.weight(1)), both ? refresh : null, paste);
    const headW = side ? Math.round((inner - 16) * 0.55) : flat ? inner - 2 * d - 16 : inner;
    const pct = v => new Intl.NumberFormat(locale, { style: "percent", minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: "exceptZero" }).format(v / 100);
    const late = ctx.state.at && ctx.now - ctx.state.at > STALE, mins = Math.round((ctx.now - ctx.state.at) / 60000);
    const age = late ? "Notowania sprzed " + (mins >= 60 ? Math.round(mins / 60) + " h" : mins + " min") : null;
    const waiting = ctx.loadError || ctx.state.failed ? "Brak notowań" : "Pobieram notowania";
    // kafel: pozycja albo indeks; kolor i znak mówią, w którą stronę poszła sesja
    const fill = r => (!r.live || Math.abs(r.pct) < 0.005 ? [K.box, K.ink] : r.pct > 0 ? [K.accent, K.onAccent] : [K.track, K.ink]);
    const says = r => (r.name || short(r.t)) + (r.live ? " " + pct(r.pct) : ", brak notowania");
    const tap = r => openUrl(QUOTE + encodeURIComponent(r.t));
    const move = (r, ink) => say(r.live ? pct(r.pct) : "–", 13, Normal, ink, M.semantics({ contentDescription: says(r) }));
    const strip = (r, m) => { const [bg, ink] = fill(r); return Row(m.clip(RoundedCornerShape(12)).background(bg).clickable(tap(r)).padding({ horizontal: 8 }), { verticalAlignment: middle, horizontalArrangement: gap(6) }, say(r.name || short(r.t), 13, SemiBold, ink, M.weight(1)), move(r, ink)); };
    const block = (r, m, more) => { const [bg, ink] = fill(r); return Column(m.clip(RoundedCornerShape(12)).background(bg).clickable(tap(r)).padding({ horizontal: 4 }), { verticalArrangement: gap(4, Alignment.CenterVertically), horizontalAlignment: Alignment.CenterHorizontally },
      say(r.name || short(r.t), 13, SemiBold, ink), more && r.level ? say(r.level, 13, Normal, ink) : null, move(r, ink)); };
    // pozycje: kafle w kolumnach, gdy się mieszczą; w wąskim widżecie jeden pod drugim (paski albo kafle o 2 liniach)
    const grid = (rows, m, rh, rw, more = false) => {
      if (!rows.length) return Column(m, { verticalArrangement: Arrangement.Center }, say("Sama gotówka", 15, Normal, K.soft));
      const fs = Math.min(ctx.fontScale, 1.3), cols = Math.floor(rw / ((more ? 104 : 84) * fs));
      if (rh < (cols < 2 && rw >= 140 * fs ? 36 : more ? 68 : 52) * Math.min(fs, 1.2)) return null;   // za nisko na pełny kafel: ten rozmiar zostaje bez kafli
      if (cols < 2 && rw >= 140 * fs) { const k = Math.min(rows.length, fits(rh, 36, ctx)); return LazyColumn(m, items(rows, { key: r => r.t }, r => Box(M.fillMaxWidth().fillParentMaxHeight(1 / k).padding({ vertical: 2 }), strip(r, M.fillMaxSize())))); }
      const c = Math.max(1, cols), k = Math.min(Math.ceil(rows.length / c), fits(rh, more ? 68 : 52, ctx));
      return LazyVerticalGrid(m, { columns: GridCells.Fixed(c) }, items(rows, { key: r => r.t }, r => Box(M.fillMaxWidth().fillParentMaxHeight(1 / k).padding(3), block(r, M.fillMaxSize(), more))));
    };
    if (!s) {   // dzień 1: czeka na skład z aplikacji; do tego czasu 3 rynki
      const m = ctx.state.m || {}, lvl = new Intl.NumberFormat(locale, { maximumSignificantDigits: 5 });
      const mk = MARKET.map(([t, name]) => m[t] ? { t, name, live: true, pct: (m[t][0] / m[t][1] - 1) * 100, level: lvl.format(m[t][0]) } : { t, name, live: false, pct: 0 });
      const msgW = flat ? inner - 2 * d - 20 : inner, msgS = heroSize("Czeka na", msgW, flat || H < 200 ? 20 : 28);
      const msg = say("Czeka na portfel", msgS, Bold, K.ink, M, { maxLines: 2 });
      const msgH = (textW("Czeka na portfel", msgS) > msgW * 0.94 ? 2 : 1) * msgS * 1.25;
      const free = roomH - 40 - msgH - 8, openH = free >= 52 + 44 ? 52 : 0, high = free - openH >= 3 * 56;
      const open = openH ? pill(inner >= 200 ? "Otwórz aplikację" : "Otwórz", openUrl(APP), K.box, K.ink, M.fillMaxWidth()) : null;
      const market = inner >= 190 ? (free - openH >= 44 ? Row(high || H >= 280 ? M.weight(1).fillMaxWidth() : M.fillMaxWidth().height(Math.min(72, free - openH)), { horizontalArrangement: gap(6) }, mk.map(r => block(r, M.weight(1).fillMaxHeight(), free - openH >= 72))) : null)
        : high ? Column(M.weight(1).fillMaxWidth(), { verticalArrangement: gap(6) }, mk.map(r => block(r, M.weight(1).fillMaxWidth(), false)))
        : free - openH >= 3 * 36 && inner >= 140 ? Column(M.fillMaxWidth(), { verticalArrangement: gap(4) }, mk.map(r => strip(r, M.fillMaxWidth().height(32)))) : null;
      if (flat) return root(Row(M.fillMaxSize().padding({ horizontal: E, vertical: 12 }), { horizontalArrangement: gap(8), verticalAlignment: middle }, Column(M.weight(1), label(K, "Portfel"), msg), refresh, paste));
      if (!market && !open) return root(Column(M.fillMaxSize().padding(E), top, Spacer(M.weight(1)), msg));   // sama wiadomość: u dołu, pod nią nic
      return root(Column(M.fillMaxSize().padding(E), top, msg, Spacer(M.height(8)), market, market && (high || H >= 280) ? null : Spacer(M.weight(1)), open ? Spacer(M.height(12)) : null, open));
    }
    const F = figures(s, ctx.state.q || {});
    const money = (v, signed) => new Intl.NumberFormat(locale, { style: "currency", currency: s.base, maximumFractionDigits: 0, minimumFractionDigits: 0, ...(signed ? { signDisplay: "exceptZero" } : {}) }).format(Math.round(v));
    const dir = Math.sign(Math.round(F.pct * 100)), value = money(F.value);
    const bigS = fitSize(value, flat ? inner - 2 * d - 20 : headW, [34, 28, 20, 17, 15].filter(x => x <= (flat ? 20 : small ? 28 : 34)));
    const big = say(value, bigS, Bold, K.ink), bigH = bigS * 1.25;
    const wideDay = money(F.change, true) + " · " + pct(F.pct), dayFull = F.live && textW(wideDay, 15) + 24 <= headW * 0.95;
    const day = Row(M.height(24), { horizontalArrangement: gap(4), verticalAlignment: middle },
      F.live ? Icon(["arrowDown", "minus", "arrowUp"][dir + 1], M.size(20), { tint: K.ink, bold: true, contentDescription: ["Dzień na minusie", "Dzień bez zmian", "Dzień na plusie"][dir + 1] }) : null,
      say(!F.live ? waiting : dayFull ? wideDay : pct(F.pct), 15, Medium, K.ink));
    // budżet wysokości: najpierw wartość i dzień, potem to, co się zmieści, a kafle dostają resztę
    const fitsW = t => textW(t, 15) <= headW * 0.9, resultMoney = s.d != null ? money(F.value - s.d, true) : null;
    const when = s.day ? new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", timeZone: "UTC" }).format(new Date(s.day + "T12:00:00Z")) : "";
    let rest = roomH - 40 - bigH - 24 - 10;
    const dayMoneyText = money(F.change, true) + " dziś";
    const dayMoney = F.live && !dayFull && !small && (side || rest - 22 >= 120) && fitsW(dayMoneyText) ? say(dayMoneyText, 15, Normal, K.soft, M.height(22)) : null;
    if (dayMoney && !side) rest -= 22;
    const line = (t, v) => Row(M.fillMaxWidth().height(24), { verticalAlignment: middle, horizontalArrangement: gap(8) }, say(t, 15, Normal, K.soft, M.weight(1)), say(v, 15, SemiBold, K.ink));
    const boxH = (when ? 72 : 48) + 24 + 12;
    const box = large && s.d != null && rest - boxH >= 68 ? well(K, M.fillMaxWidth(), line("Wynik", resultMoney), line("Wpłaty netto", money(s.d)), when ? line("Skład z", when) : null) : null;
    if (box) rest -= boxH;
    const metaText = age || (box ? null : resultMoney && fitsW("Wynik " + resultMoney) ? "Wynik " + resultMoney : null);
    const metaLine = metaText && !small && (!box || age) && fitsW(metaText) && (side ? roomH - 40 - bigH - 24 - (dayMoney ? 22 : 0) >= 26 : rest - 26 >= 52) ? say(metaText, 15, Normal, K.soft, M.padding({ top: 4 })) : null;
    if (metaLine && !side) rest -= 26;
    const plain = new Intl.NumberFormat(locale, { maximumFractionDigits: 0 });
    const rows = box ? F.rows.map(r => ({ ...r, level: plain.format(r.val) })) : F.rows;
    if (flat) return root(Row(M.fillMaxSize().padding({ horizontal: E, vertical: H < 130 ? 8 : 12 }), { horizontalArrangement: gap(8), verticalAlignment: middle },
      Column(M.weight(1), label(K, "Portfel"), big, day), refresh, paste));
    if (side) return root(Column(M.fillMaxSize().padding(E), top, Row(M.weight(1).fillMaxWidth(), { horizontalArrangement: gap(16) },
      Column(M.width(headW).fillMaxHeight(), big, day, dayMoney, metaLine), grid(rows, M.weight(1).fillMaxHeight(), roomH - 40, inner - headW - 16))));
    const tiles = grid(rows, M.weight(1).fillMaxWidth(), rest, inner, !!box);
    return root(Column(M.fillMaxSize().padding(E), top, big, day, dayMoney, metaLine, box ? Spacer(M.height(12)) : null, box,
      tiles ? Spacer(M.height(10)) : null, tiles ?? Spacer(M.weight(1))));
  },
};
