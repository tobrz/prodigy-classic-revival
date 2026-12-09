// Prodigy Classic Revival - graphical browser client.
// Every screen is built from DOM nodes with text set through textContent: no HTML from the server
// is ever inserted, so member-written text cannot inject markup or script.
import { EGA, adArt, cardArt, envelope, logoArt, pixelCanvas, productArt, sectionIcon, weatherIcon } from "./art.js";

const W = 640, H = 480;
const state = { cfg: null, me: null, csrf: "", unread: 0, ad: null, history: [], route: "", path: [], pathIndex: -1, timers: [] };
const screenEl = document.getElementById("screen");

// ---------------------------------------------------------------------------------------------
// helpers
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "text") el.textContent = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "style") Object.assign(el.style, v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false) el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  return el;
}
const t = (s) => document.createTextNode(s ?? "");

async function api(path, body) {
  const opts = { method: body === undefined ? "GET" : "POST", headers: { "X-Requested-With": "prodigy" }, credentials: "same-origin" };
  if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
  if (state.csrf) opts.headers["X-CSRF-Token"] = state.csrf;
  let r;
  try { r = await fetch(path, opts); } catch { throw new Error("The connection to the service was lost. Please try again."); }
  let data = {};
  const txt = await r.text();
  try { data = txt ? JSON.parse(txt) : {}; } catch { data = { error: txt || r.statusText }; }
  if (r.status === 401) { state.me = null; go("signon"); throw new Error(data.error || "Please sign on."); }
  if (!r.ok) throw new Error(data.error || txt || `Error ${r.status}`);
  return data;
}

function ago(iso) {
  if (!iso) return "never";
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 90) return "just now";
  if (s < 5400) return `${Math.round(s / 60)} min ago`;
  if (s < 86400 * 2) return `${Math.round(s / 3600)} hr ago`;
  return `${Math.round(s / 86400)} days ago`;
}
function when(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleString(undefined, { month: "2-digit", day: "2-digit", hour: "numeric", minute: "2-digit" });
}
const money = (c) => `$${(c / 100).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const isMember = () => state.me && !state.me.guest;

// ---------------------------------------------------------------------------------------------
// scaling: whole-number scale on desktop for crisp pixels; fit-to-width on small screens
function fit() {
  const vw = document.documentElement.clientWidth, vh = document.documentElement.clientHeight;
  let s = Math.min(vw / W, vh / H);
  if (s >= 1) s = Math.floor(s); else s = Math.min(vw / W, vh / H);
  const frame = document.getElementById("frame");
  frame.style.width = `${W * s}px`; frame.style.height = `${H * s}px`;
  screenEl.style.transform = `scale(${s})`;
}
window.addEventListener("resize", fit);

// ---------------------------------------------------------------------------------------------
// dialogs
function dialog(title, body, buttons = [["OK", true]], { focus } = {}) {
  return new Promise((resolve) => {
    const close = (v) => { back.remove(); resolve(v); };
    const acts = buttons.map(([label, value], i) => h("button", { class: "btn" + (i === 0 ? " yellow" : ""), type: "button", onclick: () => close(value) }, label));
    const box = h("div", { class: "dialog", role: "dialog", "aria-modal": "true", "aria-label": title },
      h("div", { class: "dt", text: title }), h("div", { class: "db" }, body), h("div", { class: "da" }, acts));
    const back = h("div", { class: "dialog-back", onkeydown: (e) => { if (e.key === "Escape") { e.stopPropagation(); close(buttons[buttons.length - 1][1]); } } }, box);
    screenEl.append(back);
    setTimeout(() => (focus || acts[0]).focus(), 0);
  });
}
const alertBox = (title, text) => dialog(title, h("div", { class: "text", text }));
async function confirmBox(title, text) { return dialog(title, h("div", { class: "text", text }), [["Yes", true], ["No", false]]); }
async function promptBox(title, label, value = "", { max = 60, mask = false } = {}) {
  const inp = h("input", { class: "field", type: mask ? "password" : "text", maxlength: max, value, style: { width: "100%" }, "aria-label": label });
  const body = h("div", {}, h("label", { class: "lbl", text: label }), inp);
  inp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); body.closest(".dialog").querySelector(".btn").click(); } });
  const ok = await dialog(title, body, [["OK", true], ["Cancel", false]], { focus: inp });
  return ok ? inp.value : null;
}
async function guard(fn) {
  try { return await fn(); } catch (e) { await alertBox("NOTICE", e.message || String(e)); return undefined; }
}

// ---------------------------------------------------------------------------------------------
// page frame: header, body, ad band, command bar
const JUMPS = {
  HIGHLIGHTS: "highlights", HOME: "highlights", MENU: "menu", INDEX: "jumpindex", NEWS: "news", HEADLINES: "news/top",
  NATIONAL: "news/national", WORLD: "news/world", BUSINESS: "news/business", TECHNOLOGY: "news/technology", TECH: "news/technology",
  SCIENCE: "news/science", ENTERTAINMENT: "news/entertainment", LOCAL: "news/local", WEATHER: "weather", FORECAST: "weather",
  SPORTS: "sports", SCORES: "sports", NFL: "sports/NFL", NBA: "sports/NBA", NHL: "sports/NHL", MLB: "sports/MLB",
  NCAAF: "sports/NCAAF", NCAAB: "sports/NCAAB", MLS: "sports/MLS", MARKETS: "markets", FINANCE: "markets", QUOTE: "markets",
  WATCHLIST: "markets", CURRENCY: "markets", CALC: "calc", MAIL: "mail", WRITE: "compose", BOARDS: "boards", BB: "boards",
  SHOP: "shop", CART: "cart", GAMES: "games", MAZE: "game/maze", TRIVIA: "game/trivia", DAILY: "game/daily",
  HANGMAN: "game/hangman", SCRAMBLE: "game/scramble", BLACKJACK: "game/blackjack", CHECKERS: "game/checkers",
  SCOREBOARD: "scores/maze", MEMBER: "member", PASSWORD: "password", PATH: "member", DIRECTORY: "directory",
  ANNOUNCEMENTS: "announcements", STATS: "stats", ABOUT: "about", MODE: "member", HELP: "help", SYSOP: "sysop",
};
function resolveJump(word) {
  const w = word.trim().toUpperCase();
  if (!w) return null;
  if (JUMPS[w]) return [w, JUMPS[w]];
  if (w.length >= 3) {
    const hits = Object.keys(JUMPS).filter((k) => k.startsWith(w));
    if (hits.length === 1) return [hits[0], JUMPS[hits[0]]];
  }
  return null;
}

let current = null; // { next, prev, keys }
function frame(title, { jump = "", ad = true, prompt = "" } = {}) {
  clearTimers();
  screenEl.replaceChildren();
  const mailflag = h("button", { class: "mailflag" + (state.unread ? " on" : ""), type: "button", title: "You have new mail", onclick: () => go("mail") },
    envelope(1), t("NEW MAIL"));
  const clock = h("span", { class: "clock" });
  const tick = () => {
    const now = new Date();
    if (state.me && state.me.mode === "historical") now.setFullYear(state.me.historical_year || 1990);
    clock.textContent = now.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  };
  tick(); every(20000, tick);
  const header = h("header", { class: "header" }, h("span", { class: "svc", text: (state.cfg?.service_name || "").slice(0, 26) }),
    h("h1", { class: "title", text: title, style: { margin: "0" } }), mailflag, clock);
  const body = h("section", { class: "body" + (ad ? "" : " noad"), "aria-label": title });
  const promptEl = h("div", { class: "prompt" }, h("span", { text: prompt || "Click a choice, type its number, or use the commands below" }),
    h("span", {}, t("JUMP word: "), h("span", { class: "jw", text: jump || "-" })));
  const btns = [["NEXT", "N"], ["BACK", "B"], ["MENU", "M"], ["JUMP", "J"], ["HELP", "H"], ["PATH", "P"], ["LOOK", "L"], ["EXIT", "E"]]
    .map(([label, key]) => h("button", { class: "btn", type: "button", "aria-keyshortcuts": key, onclick: () => command(label), title: `${label} (${key})` },
      h("u", { text: label[0] }), label.slice(1)));
  const bar = h("nav", { class: "cmdbar", "aria-label": "Commands" }, promptEl, h("div", { class: "btns" }, btns));
  screenEl.append(header, body);
  if (ad) screenEl.append(adBand());
  screenEl.append(bar);
  current = { next: null, prev: null, keys: {}, jump, title };
  return body;
}
function setPrompt(text) { const p = screenEl.querySelector(".cmdbar .prompt span"); if (p) p.textContent = text; }

function adBand() {
  const band = h("aside", { class: "adband", role: "button", tabindex: "0", "aria-label": "Advertisement. Press L to LOOK." });
  const fill = (ad) => {
    if (!ad) { band.replaceChildren(h("div", { class: "copy", text: "" })); return; }
    const colors = { computers: [EGA.blue, EGA.yellow], modems: [EGA.black, EGA.lgreen], software: [EGA.magenta, EGA.white],
      electronics: [EGA.dgray, EGA.lcyan], entertainment: [EGA.red, EGA.yellow], finance: [EGA.green, EGA.white],
      house: [EGA.brown, EGA.yellow], mailorder: [EGA.red, EGA.white], travel: [EGA.cyan, EGA.white] }[ad.category] || [EGA.blue, EGA.yellow];
    band.style.background = colors[0]; band.style.color = EGA.white;
    band.replaceChildren(h("div", { class: "art" }, adArt(ad.category, 1)),
      h("div", { class: "copy" }, h("div", { class: "head", text: ad.headline, style: { color: colors[1] } }),
        h("div", { class: "tag", text: ad.tagline }), h("div", { class: "sponsor", text: `Advertisement - ${ad.advertiser}` })),
      h("button", { class: "btn yellow look", type: "button", tabindex: "-1", text: "LOOK" }));
  };
  if (state.ad) fill(state.ad);
  api(`/api/ad?exclude=${state.ad ? state.ad.id : ""}`).then((r) => { state.ad = r.ad; fill(r.ad); }).catch(() => {});
  band.addEventListener("click", () => state.ad && go(`ad/${state.ad.id}`));
  band.addEventListener("keydown", (e) => { if (e.key === "Enter") band.click(); });
  return band;
}

function every(ms, fn) { state.timers.push(setInterval(fn, ms)); }
function clearTimers() { state.timers.forEach(clearInterval); state.timers = []; }

// Numbered list with keyboard selection.
function menuList(items, { two = false } = {}) {
  const ul = h("ul", { class: "list", role: "menu" });
  items.forEach((it, i) => {
    const li = h("li", { role: "menuitem", tabindex: "-1", class: (it.cls || ""), onclick: it.action, title: it.title || "" },
      h("span", { class: "n", text: String(i + 1) }), it.label ? h("span", { class: "lab", text: it.label, style: it.labelColor ? { color: it.labelColor } : {} }) : null,
      h("span", { class: "t", text: it.text }), it.meta ? h("span", { class: "meta", text: it.meta }) : null);
    ul.append(li);
  });
  if (two) Object.assign(ul.style, { columnCount: 2, columnGap: "16px" });
  current.menu = { items, ul, sel: -1, typed: "" };
  return ul;
}
function menuSelect(i) {
  const m = current?.menu; if (!m) return;
  const lis = m.ul.children;
  if (m.sel >= 0 && lis[m.sel]) lis[m.sel].classList.remove("sel");
  m.sel = Math.max(0, Math.min(m.items.length - 1, i));
  if (lis[m.sel]) { lis[m.sel].classList.add("sel"); lis[m.sel].scrollIntoView({ block: "nearest" }); }
}

// ---------------------------------------------------------------------------------------------
// commands and keyboard
async function command(name) {
  switch (name) {
    case "NEXT": if (current?.next) current.next(); else nextPath(); break;
    case "BACK": back(); break;
    case "MENU": go("menu"); break;
    case "JUMP": { const w = await promptBox("JUMP", "Type a JUMP word (for example WEATHER, MAIL, NEWS, SPORTS):", "", { max: 20 });
      if (w === null) return; const r = resolveJump(w);
      if (!r) { const again = await dialog("JUMP", h("div", { class: "text", text: `"${w.toUpperCase()}" is not a JUMP word.` }), [["Show JUMP index", true], ["OK", false]]); if (again) go("jumpindex"); }
      else go(r[1]); break; }
    case "HELP": go(`help/${encodeURIComponent(current?.title || "")}`); break;
    case "PATH": nextPath(); break;
    case "LOOK": if (state.ad) go(`ad/${state.ad.id}`); else alertBox("LOOK", "There is no advertisement on this page."); break;
    case "EXIT": if (await confirmBox("EXIT", "Do you want to sign off now?")) signOff(); break;
  }
}
function nextPath() {
  const p = (state.me?.path?.length ? state.me.path : ["HIGHLIGHTS", "NEWS", "WEATHER", "SPORTS", "MARKETS", "MAIL", "BOARDS"]);
  state.pathIndex = (state.pathIndex + 1) % p.length;
  const r = resolveJump(p[state.pathIndex]);
  if (r) go(r[1]);
}
document.addEventListener("keydown", (e) => {
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  if (screenEl.querySelector(".dialog-back")) return;
  const tag = (e.target.tagName || "").toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select") { if (e.key === "Escape") e.target.blur(); return; }
  if (!state.me || !current) return;
  const k = e.key;
  if (current.keys && current.keys[k.toLowerCase()]) { e.preventDefault(); current.keys[k.toLowerCase()](); return; }
  const m = current.menu;
  if (m && /^[0-9]$/.test(k)) {
    e.preventDefault();
    m.typed += k;
    const n = parseInt(m.typed, 10);
    clearTimeout(m.timer);
    const choose = () => { const it = m.items[parseInt(m.typed, 10) - 1]; m.typed = ""; if (it) it.action(); };
    if (n * 10 > m.items.length || m.typed.length >= 2) choose(); else { menuSelect(n - 1); m.timer = setTimeout(choose, 900); }
    return;
  }
  if (m && (k === "ArrowDown" || k === "ArrowUp")) { e.preventDefault(); menuSelect(m.sel + (k === "ArrowDown" ? 1 : -1)); return; }
  if (m && k === "Enter" && m.sel >= 0) { e.preventDefault(); m.items[m.sel].action(); return; }
  if (k === "Escape" || k === "Backspace") { e.preventDefault(); back(); return; }
  if (k === "Home") { e.preventDefault(); go("highlights"); return; }
  if (k === "PageDown" && current.next) { e.preventDefault(); current.next(); return; }
  if (k === "PageUp" && current.prev) { e.preventDefault(); current.prev(); return; }
  const map = { n: "NEXT", b: "BACK", m: "MENU", j: "JUMP", h: "HELP", p: "PATH", l: "LOOK", e: "EXIT" };
  if (map[k.toLowerCase()]) { e.preventDefault(); command(map[k.toLowerCase()]); }
});

// ---------------------------------------------------------------------------------------------
// router
function go(route, { replace = false } = {}) {
  if (!replace && state.route && state.route !== route) state.history.push(state.route);
  if (state.history.length > 40) state.history.shift();
  state.route = route;
  history.replaceState(null, "", `#/${route}`);
  render(route);
}
function back() {
  const prev = state.history.pop();
  if (prev) { state.route = prev; history.replaceState(null, "", `#/${prev}`); render(prev); }
  else go("highlights", { replace: true });
}
async function render(route) {
  if (!state.me && route !== "signon" && route !== "join") return signOn();
  const [head, ...rest] = route.split("/");
  const arg = rest.join("/");
  const pages = { signon: signOn, join, highlights, menu, jumpindex: jumpIndex, news: arg ? newsList : newsMenu, article, retro,
    weather, sports: arg ? scoreboard : sportsMenu, standings, markets, calc, mail, folder: mailFolder, msg: mailMsg, compose,
    boards, board, topic, shop, dept: department, cart, orders, games, game, scores, ad: adPage, member, password: changePassword,
    account, directory, profile, announcements, stats, about, help, sysop };
  const fn = pages[head];
  if (!fn) return go("highlights", { replace: true });
  try { await fn(arg); } catch (e) {
    if (state.me) { frame("NOTICE").append(h("div", { class: "panel" }, h("div", { class: "h2", text: "This page could not be shown" }), h("div", { class: "text", text: e.message }))); }
  }
}

// ---------------------------------------------------------------------------------------------
// sign-on
function stars(n = 40) {
  const box = h("div", { class: "stars", "aria-hidden": "true" });
  let seed = 7;
  for (let i = 0; i < n; i++) { seed = (seed * 9301 + 49297) % 233280; const x = seed % 640; seed = (seed * 9301 + 49297) % 233280; box.append(h("i", { style: { left: `${x}px`, top: `${seed % 60}px` } })); }
  return box;
}
async function signOn() {
  clearTimers(); current = null;
  const cfg = state.cfg;
  const mid = h("input", { class: "field", id: "mid", autocomplete: "username", maxlength: 12, autocapitalize: "characters", spellcheck: "false", style: { width: "100%", textTransform: "uppercase" }, "aria-label": "Member ID" });
  const pw = h("input", { class: "field", id: "pw", type: "password", autocomplete: "current-password", maxlength: 72, style: { width: "100%" }, "aria-label": "Password" });
  const msg = h("div", { class: "warn small", style: { minHeight: "16px", marginTop: "4px" }, role: "alert" });
  const submit = async (e) => {
    e?.preventDefault();
    msg.textContent = "";
    try {
      const r = await api("/api/login", { member_id: mid.value, password: pw.value });
      state.csrf = r.csrf; await connect(r.member);
    } catch (err) { msg.textContent = err.message; pw.value = ""; pw.focus(); }
  };
  const form = h("form", { class: "form panel", onsubmit: submit, "aria-label": "Sign on" },
    h("div", { class: "row" }, h("div", { class: "col", style: { flex: "1", minWidth: "0" } }, h("label", { class: "lbl", for: "mid", text: "MEMBER ID", style: { color: EGA.blue } }), mid),
      h("div", { class: "col", style: { flex: "1", minWidth: "0" } }, h("label", { class: "lbl", for: "pw", text: "PASSWORD", style: { color: EGA.blue } }), pw)),
    msg,
    h("div", { class: "row", style: { marginTop: "6px", justifyContent: "space-between" } },
      h("button", { class: "btn yellow", type: "submit", text: "SIGN ON" }),
      cfg?.registration ? h("button", { class: "btn", type: "button", text: "NEW MEMBER", onclick: () => go("join") }) : null,
      cfg?.guest ? h("button", { class: "btn", type: "button", text: "GUEST", onclick: async () => {
        try { const r = await api("/api/guest", {}); state.csrf = r.csrf; await connect(r.member); } catch (err) { msg.textContent = err.message; } } }) : null));
  const secure = location.protocol === "https:";
  screenEl.replaceChildren(h("div", { class: "signon" },
    h("div", { class: "sky" }), stars(),
    h("div", { class: "emblem" }, logoArt(2)),
    h("div", { class: "brand" }, h("div", { class: "name", text: cfg?.service_name || "" }), h("div", { class: "desc", text: cfg?.description || "" }),
      h("div", { class: "desc small yellow", text: cfg?.motd || "" })),
    form,
    h("div", { style: { position: "absolute", left: "150px", top: "350px", width: "340px" }, class: "small" },
      h("div", { text: secure ? "Your connection to this page is encrypted (HTTPS)." : "Note: this page is not using HTTPS, so your password is sent unencrypted.", class: secure ? "ok" : "warn" }),
      h("div", { class: "dim", text: "One member ID works here, over SSH and over Telnet." })),
    h("div", { class: "foot", text: "An independent, non-commercial tribute. Not affiliated with or endorsed by Prodigy Services Company, IBM, Sears or any successor. All advertisers and products are fictional." })));
  setTimeout(() => mid.focus(), 0);
}

async function join() {
  clearTimers(); current = null;
  const name = h("input", { class: "field", maxlength: 40, style: { width: "100%" }, "aria-label": "Display name", autocomplete: "nickname" });
  const pw = h("input", { class: "field", type: "password", maxlength: 72, style: { width: "100%" }, "aria-label": "Password", autocomplete: "new-password" });
  const pw2 = h("input", { class: "field", type: "password", maxlength: 72, style: { width: "100%" }, "aria-label": "Password again", autocomplete: "new-password" });
  const loc = h("input", { class: "field", maxlength: 60, style: { width: "100%" }, "aria-label": "ZIP code or city" });
  const msg = h("div", { class: "warn small", role: "alert", style: { minHeight: "16px" } });
  const submit = async (e) => {
    e.preventDefault(); msg.textContent = "";
    if (pw.value !== pw2.value) { msg.textContent = "The two passwords do not match."; return; }
    try {
      const r = await api("/api/register", { display_name: name.value, password: pw.value, location: loc.value });
      state.csrf = r.csrf;
      await dialog("WELCOME, NEW MEMBER", h("div", {}, h("div", { text: "Your MEMBER ID is:" }),
        h("div", { class: "word", text: r.new_member_id, style: { color: EGA.blue, margin: "8px 0" } }),
        h("div", { class: "text", text: "Write it down. You will use it with your password to sign on here, over SSH, or over Telnet." })));
      await connect(r.member);
    } catch (err) { msg.textContent = err.message; }
  };
  screenEl.replaceChildren(h("div", { class: "signon" }, h("div", { class: "sky" }), stars(),
    h("div", { class: "brand", style: { top: "30px" } }, h("div", { class: "name", text: "NEW MEMBER ENROLLMENT", style: { fontSize: "26px" } })),
    h("form", { class: "panel", onsubmit: submit, style: { position: "absolute", left: "120px", top: "110px", width: "400px" } },
      h("label", { class: "lbl", text: "Your name as other members will see it", style: { color: EGA.blue } }), name,
      h("label", { class: "lbl", text: "Choose a password (at least 8 characters)", style: { color: EGA.blue } }), pw,
      h("label", { class: "lbl", text: "Type the password again", style: { color: EGA.blue } }), pw2,
      h("label", { class: "lbl", text: "ZIP code or city for your weather (optional)", style: { color: EGA.blue } }), loc,
      msg,
      h("div", { class: "row", style: { justifyContent: "space-between", marginTop: "8px" } },
        h("button", { class: "btn yellow", type: "submit", text: "JOIN" }), h("button", { class: "btn", type: "button", text: "CANCEL", onclick: () => go("signon") })))));
  setTimeout(() => name.focus(), 0);
}

async function connect(member) {
  const steps = ["Contacting the service...", "Verifying your member ID...", "Opening Today's Highlights..."];
  const bar = h("i");
  const log = h("div");
  screenEl.replaceChildren(h("div", { class: "connecting", role: "status" }, log, h("div", { class: "bar" }, bar)));
  for (let i = 0; i < steps.length; i++) { log.append(h("div", { text: steps[i] })); bar.style.width = `${((i + 1) / steps.length) * 100}%`; await new Promise((r) => setTimeout(r, 180)); }
  await refreshMe();
  if (state.me?.must_change_password) { state.history = []; go("password", { replace: true }); return; }
  state.history = [];
  go("highlights", { replace: true });
}
async function refreshMe() {
  const r = await api("/api/me");
  if (!r.member) { state.me = null; return; }
  state.me = { ...r.member, mode: r.mode, historical_year: r.historical_year };
  state.csrf = r.csrf; state.unread = r.unread;
  const flag = screenEl.querySelector(".mailflag");
  if (flag) flag.classList.toggle("on", state.unread > 0);
}
async function signOff() {
  const name = state.me?.display_name || "";
  try { await api("/api/logout", {}); } catch { /* ignore */ }
  state.me = null; state.csrf = ""; state.history = [];
  clearTimers(); current = null;
  screenEl.replaceChildren(h("div", { class: "signon" }, h("div", { class: "sky" }), stars(),
    h("div", { class: "brand" }, h("div", { class: "name", text: "THANK YOU" }), h("div", { class: "desc", text: `Thank you for using ${state.cfg?.service_name || "the service"}, ${name}. Goodbye!` })),
    h("div", { class: "form", style: { textAlign: "center" } }, h("button", { class: "btn yellow", type: "button", text: "SIGN ON AGAIN", onclick: () => go("signon") }))));
}

// ---------------------------------------------------------------------------------------------
// Today's Highlights
const LABEL_COLORS = { NEWS: EGA.lcyan, WORLD: EGA.lcyan, RETRO: EGA.lcyan, WEATHER: EGA.lgreen, SPORTS: EGA.yellow, MARKETS: EGA.lgreen, BOARDS: EGA.white, GAMES: EGA.yellow, MAIL: EGA.lred, SERVICE: EGA.white };
async function highlights() {
  const body = frame("TODAY'S HIGHLIGHTS", { jump: "HIGHLIGHTS", prompt: "Click a highlight or type its number" });
  const draw = async () => {
    const d = await api("/api/highlights");
    state.unread = d.unread;
    screenEl.querySelector(".mailflag")?.classList.toggle("on", d.unread > 0);
    const items = [];
    d.items.forEach((x) => items.push({ label: x.label, text: x.text, meta: x.source || x.date || "", action: () => go(x.route) }));
    if (!d.items.length) items.push({ label: "NEWS", text: "Headlines are being gathered. Please check back shortly.", action: () => go("news") });
    const w = d.weather;
    items.push({ label: "WEATHER", text: w ? `${w.place}: ${w.temp ?? "--"}°${w.unit || ""} ${w.conditions}. ${w.next}${w.stale ? " (not current)" : ""}` : "Weather information is temporarily unavailable.", action: () => go("weather") });
    items.push({ label: "SPORTS", text: d.sports || "Scores, schedules and sports news.", action: () => go("sports") });
    items.push({ label: "MARKETS", text: d.markets, action: () => go("markets") });
    items.push({ label: "BOARDS", text: d.board ? `"${d.board.subject}" on ${d.board.board} (${d.board.notes} note${d.board.notes === 1 ? "" : "s"})` : "Start a conversation on the bulletin boards!", action: () => go(d.board ? d.board.route : "boards") });
    items.push({ label: "GAMES", text: `Featured game: ${d.game.name}`, action: () => go(`game/${d.game.key}`) });
    if (isMember()) items.push({ label: "MAIL", text: d.unread ? `You have ${d.unread} new message${d.unread === 1 ? "" : "s"}.` : "No new mail. Write to a friend!", action: () => go("mail") });
    if (d.announcement) items.push({ label: "SERVICE", text: d.announcement.title + (d.announcement.fictional ? " (fictional)" : ""), action: () => go("announcements") });
    items.forEach((it) => { it.labelColor = LABEL_COLORS[it.label]; });
    const hour = new Date().getHours();
    const hello = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
    const top = h("div", { class: "row", style: { alignItems: "center", marginBottom: "6px" } },
      w ? weatherIcon(w.icon, 1) : sectionIcon("news", 1),
      h("div", { class: "grow" }, h("div", { class: "h1", text: d.date.toUpperCase(), style: { margin: "0" } }),
        h("div", { class: "small", text: `${hello}, ${state.me.display_name}!` + (d.mode === "historical" ? "   HISTORICAL MODE - a 1990 simulation" : "") })),
      h("div", { class: "small dim", text: d.mode === "live" ? `News updated ${ago(d.news_updated)}${d.news_stale ? " (some sources not current)" : ""}` : "" }));
    body.replaceChildren(top, h("div", { class: "stripe" }), menuList(items));
  };
  await draw();
  every(60000, () => draw().catch(() => {}));
}

// ---------------------------------------------------------------------------------------------
// service directory and jump index
async function menu() {
  const body = frame("SERVICE DIRECTORY", { jump: "MENU", prompt: "Choose a service" });
  const tiles = [["news", "NEWS", "Today's headlines", "news"], ["weather", "WEATHER", "Conditions & forecasts", "weather"],
    ["sports", "SPORTS", "Scores & schedules", "sports"], ["markets", "MARKETS", "Rates, quotes, calculators", "markets"],
    ["mail", "MESSAGES", "Your Message Center", "mail"], ["boards", "BOARDS", "Member discussions", "boards"],
    ["shop", "SHOPPING", "Catalog (simulated)", "shop"], ["games", "GAMES", "Play & high scores", "games"],
    ["member", "MEMBER", "Your account & settings", "member"], ["service", "SERVICE", "News from the service", "announcements"],
    ["help", "HELP", "How to get around", "help"]];
  if (state.me?.role === "sysop" && isMember()) tiles.push(["sysop", "SYSOP", "Administration", "sysop"]);
  const grid = h("div", { class: "tiles" });
  const items = tiles.map(([icon, label, desc, route]) => ({ text: label, action: () => go(route), icon, desc }));
  items.forEach((it, i) => grid.append(h("div", { class: "tile", role: "button", tabindex: "0", onclick: it.action, onkeydown: (e) => e.key === "Enter" && it.action() },
    sectionIcon(it.icon, 2), h("div", { class: "tl", text: `${i + 1} ${it.text}` }), h("div", { class: "td", text: it.desc }))));
  body.append(grid);
  current.menu = { items, ul: grid, sel: -1, typed: "" };
}
async function jumpIndex() {
  const body = frame("JUMP INDEX", { jump: "INDEX", prompt: "Click a word to go there" });
  const words = Object.keys(JUMPS).filter((w) => w !== "SYSOP" || state.me?.role === "sysop").sort();
  const box = h("div", { style: { columnCount: 5, fontSize: "13px", lineHeight: "17px" } });
  words.forEach((w) => box.append(h("div", { text: w, style: { cursor: "pointer", color: EGA.yellow }, onclick: () => go(JUMPS[w]) })));
  body.append(h("div", { class: "h2", text: "Type J for JUMP and one of these words, from any page:" }), box);
}

// ---------------------------------------------------------------------------------------------
// news
async function newsMenu() {
  const body = frame("NEWS", { jump: "NEWS", prompt: "Choose a news desk" });
  const d = await api("/api/news");
  const items = [{ text: d.mode === "historical" ? "All retrospectives" : "Top headlines (all desks)", action: () => go("news/top") }];
  d.categories.forEach((c) => items.push({
    text: c.title, cls: c.historical ? "" : (c.sources ? "" : "dim"),
    meta: c.historical ? `${c.count} retrospectives` : (c.sources ? `updated ${ago(c.updated)}${c.stale ? " - NOT CURRENT" : ""}` : "no sources configured"),
    action: () => (c.historical || c.sources) ? go(`news/${c.key}`) : alertBox("NEWS", "This desk has no news sources configured on this service.") }));
  body.append(h("div", { class: "row" }, sectionIcon("news", 3), h("div", { class: "grow" },
    h("div", { class: "h1", text: d.mode === "historical" ? "NEWS RETROSPECTIVES, 1990" : "THE NEWS DESK" }),
    h("div", { class: "small dim", text: d.mode === "historical" ? "Summaries written for this service about real events of 1990. Not archival articles." : "Headlines and summaries from the sources each story names." }),
    h("div", { class: "stripe" }), menuList(items))));
}
async function newsList(cat) {
  const d = await api(`/api/news/${encodeURIComponent(cat)}`);
  const body = frame(d.title, { jump: cat === "top" ? "HEADLINES" : cat.toUpperCase(), prompt: "Choose a story   NEXT/PgDn = next page" });
  const per = 13; let page = 0;
  const pages = Math.max(1, Math.ceil(d.items.length / per));
  const status = d.historical ? "Retrospectives written for this service." :
    (d.sources === 0 ? "No news sources are configured for this desk." : `Updated ${ago(d.updated)}`);
  const draw = () => {
    const slice = d.items.slice(page * per, page * per + per);
    const items = slice.map((n) => ({ text: n.title, meta: n.source || n.date || "", action: () => go(n.route) }));
    body.replaceChildren(h("div", { class: "row", style: { justifyContent: "space-between" } },
      h("div", { class: d.stale ? "warn small" : "small yellow", text: status }),
      h("div", { class: "small" }, d.stale ? h("span", { class: "notice", text: "NOT CURRENT" }) : null, t(`  Page ${page + 1} of ${pages}`))),
      items.length ? menuList(items) : h("div", { class: "panel", style: { marginTop: "20px" } }, h("div", { class: "h2", text: "No stories are available right now." }),
        h("div", { text: "The news desk refreshes regularly; please try again later." })));
  };
  current.next = () => { if (page < pages - 1) { page++; draw(); } };
  current.prev = () => { if (page > 0) { page--; draw(); } };
  draw();
}
async function article(id) {
  const n = await api(`/api/article/${encodeURIComponent(id)}`);
  const body = frame(n.category_title || "NEWS", { jump: "NEWS", prompt: "BACK returns to the headlines" });
  body.append(h("div", { class: "row" }, sectionIcon("news", 2), h("div", { class: "grow" },
    h("div", { class: "h1", text: n.title }),
    h("div", { class: "small yellow", text: `${n.source}  -  ${when(n.published)}` }))),
    h("div", { class: "stripe" }),
    h("div", { class: "panel", style: { marginTop: "8px" } }, h("div", { class: "text", text: n.summary || "(The source provides only a headline for this story.)" })),
    h("div", { class: "small", style: { marginTop: "10px" } }, t("Full story at the source: "),
      h("a", { href: n.url, target: "_blank", rel: "noopener noreferrer nofollow", text: n.url.length > 70 ? n.url.slice(0, 70) + "..." : n.url, style: { color: EGA.lcyan } })),
    h("div", { class: "small dim", text: "This service shows the headline and summary published in the source's own feed, with attribution." }));
}
async function retro(id) {
  const n = await api(`/api/retro/${encodeURIComponent(id)}`);
  const body = frame("RETROSPECTIVE", { jump: "NEWS" });
  body.append(h("div", { class: "notice", text: "RETROSPECTIVE - written for this service; not an archival 1990 article" }),
    h("div", { class: "h1", text: n.title, style: { marginTop: "8px" } }), h("div", { class: "small yellow", text: n.date }),
    h("div", { class: "panel", style: { marginTop: "8px" } }, h("div", { class: "text", text: n.summary })));
}

// ---------------------------------------------------------------------------------------------
// weather
async function weather(q) {
  const query = q ? decodeURIComponent(q) : "";
  const body = frame("WEATHER", { jump: "WEATHER", prompt: "F=find a place   S=save this place   Y=make it my location   R=refresh" });
  body.append(h("div", { class: "h2", text: "Gathering the latest observations..." }));
  const d = await api(`/api/weather${query ? `?q=${encodeURIComponent(query)}` : ""}`);
  current.keys.f = async () => { const p = await promptBox("WEATHER", "ZIP code or city (e.g. 53703 or Paris, France):"); if (p) go(`weather/${encodeURIComponent(p)}`); };
  current.keys.r = async () => { await api(`/api/weather?refresh=1${query ? `&q=${encodeURIComponent(query)}` : ""}`).catch(() => {}); render(state.route); };
  current.keys.s = () => guard(async () => { if (!isMember()) throw new Error("Saving places is for members."); await api("/api/weather/location", { q: query || d.place, save_only: true }); await refreshMe(); await alertBox("WEATHER", `${d.place} saved.`); });
  current.keys.y = () => guard(async () => { if (!isMember()) throw new Error("Members can set a preferred location."); await api("/api/weather/location", { q: query || d.place }); await refreshMe(); await alertBox("WEATHER", `Your location is now ${d.place}.`); });
  if (d.error && !d.report) { body.replaceChildren(h("div", { class: "panel" }, h("div", { class: "h2", text: "Weather unavailable" }), h("div", { class: "text", text: d.error }))); return; }
  const rep = d.report, cur = rep.current || {};
  const now = h("div", { class: "panel", style: { width: "250px" } },
    h("div", { class: "h2", text: "NOW" }),
    h("div", { class: "wx-now" }, weatherIcon(rep.icon, 2), h("div", {}, h("div", { class: "wx-temp", text: cur.temp != null ? `${cur.temp}°` : "--" }), h("div", { style: { fontWeight: 900 }, text: cur.conditions || "" }))),
    h("table", { class: "grid", style: { color: EGA.black, marginTop: "6px" } }, h("tbody", {},
      ...[["Humidity", cur.humidity != null ? `${cur.humidity}%` : "--"], ["Wind", cur.wind_speed != null ? `${cur.wind_dir || ""} ${cur.wind_speed} ${rep.speed_unit || ""}` : "--"],
        ["Dew point", cur.dewpoint != null ? `${cur.dewpoint}°${rep.temp_unit || ""}` : "--"], ["Pressure", cur.pressure != null ? `${cur.pressure}` : "--"],
        ["Precip (hr)", cur.precip_last_hour != null ? `${cur.precip_last_hour}` : "--"]].map(([a, b]) => h("tr", {}, h("td", { text: a }), h("td", { text: b, style: { fontWeight: 900 } }))))));
  const fc = h("div", { class: "forecast" });
  (rep.periods || []).slice(0, 7).forEach((p) => fc.append(h("div", { class: "fc" + (p.is_day === false ? " night" : "") },
    h("div", { text: (p.name || "").replace(" Night", " Nt").slice(0, 10), style: { fontWeight: 900 } }), weatherIcon(p.icon, 1),
    h("div", { class: "ft", text: p.temp != null ? `${p.temp}°` : "" }), p.low != null ? h("div", { text: `low ${p.low}°` }) : null,
    h("div", { text: (p.short || "").slice(0, 22) }), p.pop ? h("div", { class: "yellow", text: `${p.pop}%` }) : null)));
  const alerts = (rep.alerts || []);
  body.replaceChildren(
    h("div", { class: "row", style: { justifyContent: "space-between", alignItems: "baseline" } }, h("div", { class: "h1", text: `WEATHER FOR ${d.place.toUpperCase()}` }),
      d.stale ? h("span", { class: "notice", text: "NOT CURRENT" }) : null),
    h("div", { class: "small yellow", text: `Source: ${rep.provider || ""}${rep.station ? ` (${rep.station})` : ""}   Observed ${when(rep.observed_at)}   Retrieved ${ago(rep.fetched_at)}` }),
    h("div", { class: "row", style: { marginTop: "6px" } }, now, h("div", { class: "grow col" }, h("div", { class: "h2", text: "FORECAST" }), fc,
      alerts.length ? h("div", { class: "panel yellow", style: { padding: "4px 6px" } }, ...alerts.slice(0, 2).map((a) => h("div", { class: "small", text: `${a.event}: ${a.headline || ""}`.slice(0, 120), style: { fontWeight: 900 } })))
        : h("div", { class: "small dim", text: d.place && rep.provider === "National Weather Service" ? "No active weather alerts for this location." : "Alerts are available for US locations." }))));
  if (isMember() && state.me.saved_locations?.length) {
    body.append(h("div", { class: "small", style: { marginTop: "4px" } }, t("Saved places: "),
      ...state.me.saved_locations.map((p) => h("button", { class: "btn small", type: "button", text: p, onclick: () => go(`weather/${encodeURIComponent(p)}`), style: { marginRight: "4px" } }))));
  }
}

// ---------------------------------------------------------------------------------------------
// sports
async function sportsMenu() {
  const body = frame("SPORTS", { jump: "SPORTS", prompt: "Choose a league" });
  const d = await api("/api/sports");
  const items = [{ text: "Sports headlines", action: () => go("news/sports") }, ...d.leagues.map((l) => ({ text: `${l.name} scores & schedule`, action: () => go(`sports/${l.key}`) })),
    { text: "League standings", meta: d.standings ? "" : "premium key needed", action: () => d.standings ? go("standings") : alertBox("STANDINGS", "Standings need a premium TheSportsDB key on this service.") }];
  body.append(h("div", { class: "row" }, sectionIcon("sports", 3), h("div", { class: "grow" }, h("div", { class: "h1", text: "THE SPORTS DESK" }), h("div", { class: "small yellow", text: d.note }), h("div", { class: "stripe" }), menuList(items))));
}
async function scoreboard(league) {
  const d = await api(`/api/sports/${encodeURIComponent(league)}`);
  const body = frame(`${d.league} SCOREBOARD`, { jump: d.league, prompt: "R=refresh" });
  const days = Object.keys(d.days || {}).sort();
  const box = h("div", { class: "scroll", style: { height: "250px" } });
  const label = (day) => { const delta = Math.round((new Date(day) - new Date(d.today)) / 86400000); return (delta === -1 ? "YESTERDAY" : delta === 0 ? "TODAY" : delta === 1 ? "TOMORROW" : day) + " - " + new Date(`${day}T12:00:00`).toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" }).toUpperCase(); };
  days.forEach((day) => {
    box.append(h("div", { class: "h2", text: label(day) }));
    const games = d.days[day];
    if (games === null) { box.append(h("div", { class: "small warn", text: "   Not available right now." })); return; }
    if (!games.length) { box.append(h("div", { class: "small dim", text: "   No games listed." })); return; }
    const tb = h("tbody");
    games.forEach((g) => tb.append(h("tr", {}, h("td", { text: g.away }), h("td", { class: "r", text: g.away_score ?? "" }), h("td", { text: "at" , class: "dim" }),
      h("td", { text: g.home }), h("td", { class: "r", text: g.home_score ?? "" }),
      h("td", { class: g.state === "final" ? "yellow" : g.state === "in progress" ? "ok" : "dim", text: g.state === "final" ? "FINAL" : g.state === "scheduled" ? (g.timestamp ? new Date(g.timestamp + "Z").toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }) : "scheduled") : (g.progress || g.state).toUpperCase() }))));
    box.append(h("table", { class: "grid" }, tb));
  });
  body.append(h("div", { class: "h1", text: d.name }), box,
    h("div", { class: "small yellow", text: `${d.note}` }), h("div", { class: "small dim", text: `Source: ${d.source} - updated ${ago(d.fetched)}${d.stale ? " - NOT CURRENT" : ""}` }));
  current.keys.r = () => render(state.route);
}
async function standings() {
  const body = frame("STANDINGS", { jump: "SPORTS" });
  const s = await api("/api/sports");
  body.append(menuList(s.leagues.map((l) => ({ text: l.name, action: async () => {
    const d = await guard(() => api(`/api/standings/${l.key}`)); if (!d) return;
    if (d.error) return alertBox("STANDINGS", d.error);
    const tb = h("tbody"); (d.rows || []).slice(0, 16).forEach((r) => tb.append(h("tr", {}, ...[r.rank, r.team, r.w, r.l, r.d ?? "", r.pts ?? ""].map((v, i) => h("td", { class: i > 1 ? "r" : "", text: v ?? "" })))));
    await dialog(`${l.name} ${d.season || ""}`, h("table", { class: "grid", style: { color: EGA.black } }, h("thead", {}, h("tr", {}, ...["#", "Team", "W", "L", "D", "Pts"].map((x) => h("th", { text: x })))), tb));
  } }))));
}

// ---------------------------------------------------------------------------------------------
// markets
async function markets() {
  const body = frame("MARKETS", { jump: "MARKETS", prompt: "Q=quote a symbol   W=edit watchlist   C=convert currency   K=calculators" });
  const d = await api("/api/markets");
  const left = h("div", { class: "grow" });
  if (!d.quotes_configured) {
    left.append(h("div", { class: "panel yellow" }, h("div", { class: "h2", text: "STOCK QUOTES ARE NOT CONFIGURED" }),
      h("div", { class: "text small", text: "This service has no market-data key, so it shows no stock prices rather than inventing them. The operator can add a free Finnhub or Alpha Vantage key." })));
  } else {
    const tb = h("tbody");
    d.quotes.forEach((q) => tb.append(q.error ? h("tr", {}, h("td", { text: q.symbol }), h("td", { colspan: "4", class: "warn", text: q.error }))
      : h("tr", {}, h("td", { text: q.symbol, style: { fontWeight: 900 } }), h("td", { class: "r", text: q.price?.toFixed(2) }),
        h("td", { class: "r " + ((q.change || 0) >= 0 ? "up" : "down"), text: `${(q.change || 0) >= 0 ? "+" : ""}${(q.change || 0).toFixed(2)}` }),
        h("td", { class: "r " + ((q.pct || 0) >= 0 ? "up" : "down"), text: `${(q.pct || 0).toFixed(2)}%` }), h("td", { class: "dim small", text: q.name || (q.stale ? "not current" : "") }))));
    left.append(h("div", { class: "h2", text: "QUOTES" }), h("table", { class: "grid" }, h("thead", {}, h("tr", {}, ...["Symbol", "Last", "Change", "%", ""].map((x, i) => h("th", { class: i && i < 4 ? "r" : "", text: x })))), tb),
      h("div", { class: "small yellow", text: `Source: ${d.quote_source}. Free data may be delayed; it is never labelled real-time here.` }));
  }
  const fx = d.currencies || {};
  const right = h("div", { class: "panel cyan", style: { width: "210px" } }, h("div", { class: "h2", text: `1 ${fx.base || "USD"} BUYS` }));
  if (fx.error) right.append(h("div", { class: "small", text: fx.error }));
  else {
    const tb = h("tbody"); Object.entries(fx.rates || {}).forEach(([k, v]) => tb.append(h("tr", {}, h("td", { text: k, style: { fontWeight: 900 } }), h("td", { class: "r", text: Number(v).toFixed(4) }))));
    right.append(h("table", { class: "grid" }, tb), h("div", { class: "small", text: `ECB reference rates, ${fx.date || ""}${fx.stale ? " (not current)" : ""}` }));
  }
  body.append(h("div", { class: "row" }, sectionIcon("markets", 2), h("div", { class: "h1", text: "MARKETS & MONEY" })), h("div", { class: "row" }, left, right));
  current.keys.q = async () => { const s = await promptBox("QUOTE", "Stock symbol (e.g. IBM):", "", { max: 10 }); if (!s) return;
    const q = await guard(() => api(`/api/quote/${encodeURIComponent(s)}`)); if (!q) return;
    if (q.error) return alertBox("QUOTE", q.error);
    alertBox(`QUOTE: ${q.symbol}`, `Last ${q.price}\nChange ${q.change} (${q.pct}%)\nOpen ${q.open}  High ${q.high}  Low ${q.low}\nPrevious close ${q.prev_close}\n${when(q.timestamp)} - ${q.source}\n${q.delay || ""}`); };
  current.keys.w = async () => { if (!isMember()) return alertBox("WATCHLIST", "Watchlists are for members.");
    const s = await promptBox("WATCHLIST", "Symbols separated by spaces:", (state.me.watchlist || []).join(" "), { max: 120 }); if (s === null) return;
    await guard(async () => { await api("/api/watchlist", { symbols: s.split(/[\s,]+/).filter(Boolean) }); await refreshMe(); render(state.route); }); };
  current.keys.c = async () => { const amt = await promptBox("CONVERT", "Amount:", "100", { max: 12 }); if (amt === null) return;
    const frm = await promptBox("CONVERT", "From currency (3 letters):", fx.base || "USD", { max: 3 }); if (!frm) return;
    const to = await promptBox("CONVERT", "To currency (3 letters):", "EUR", { max: 3 }); if (!to) return;
    const r = await guard(() => api(`/api/convert?amount=${encodeURIComponent(amt)}&from=${encodeURIComponent(frm)}&to=${encodeURIComponent(to)}`)); if (!r) return;
    alertBox("CONVERT", r.error || `${r.amount} ${r.from} = ${r.value.toFixed(2)} ${r.to}\n(${r.source}, ${r.date})`); };
  current.keys.k = () => go("calc");
}
async function calc() {
  const body = frame("FINANCIAL CALCULATORS", { jump: "CALC", ad: true });
  const mk = (label, v) => { const i = h("input", { class: "field", value: v, maxlength: 14, style: { width: "120px" }, "aria-label": label }); return [h("label", { class: "lbl", text: label }), i]; };
  const [l1, p] = mk("Loan amount ($)", "20000"), [l2, r] = mk("Annual interest rate (%)", "7.5"), [l3, y] = mk("Years", "5");
  const out1 = h("div", { class: "h2" });
  const [l4, pv] = mk("Starting savings ($)", "1000"), [l5, mo] = mk("Added each month ($)", "100"), [l6, r2] = mk("Annual return (%)", "5"), [l7, y2] = mk("Years", "10");
  const out2 = h("div", { class: "h2" });
  body.append(h("div", { class: "row" },
    h("div", { class: "panel blue grow" }, h("div", { class: "h1", text: "LOAN PAYMENT" }), l1, p, l2, r, l3, y,
      h("div", { style: { marginTop: "8px" } }, h("button", { class: "btn", type: "button", text: "CALCULATE", onclick: () => guard(async () => { const x = await api(`/api/calc?type=loan&principal=${encodeURIComponent(p.value)}&rate=${encodeURIComponent(r.value)}&years=${encodeURIComponent(y.value)}`); out1.textContent = `Monthly payment: ${money(Math.round(x.value * 100))}`; }) })), out1),
    h("div", { class: "panel blue grow" }, h("div", { class: "h1", text: "SAVINGS GROWTH" }), l4, pv, l5, mo, l6, r2, l7, y2,
      h("div", { style: { marginTop: "8px" } }, h("button", { class: "btn", type: "button", text: "CALCULATE", onclick: () => guard(async () => { const x = await api(`/api/calc?type=savings&present=${encodeURIComponent(pv.value)}&monthly=${encodeURIComponent(mo.value)}&rate=${encodeURIComponent(r2.value)}&years=${encodeURIComponent(y2.value)}`); out2.textContent = `Future value: ${money(Math.round(x.value * 100))}`; }) })), out2)));
}

// ---------------------------------------------------------------------------------------------
// Message Center
function membersOnly(body, what) {
  if (isMember()) return false;
  body.append(h("div", { class: "panel", style: { marginTop: "30px" } }, h("div", { class: "h2", text: `${what} is for members` }),
    h("div", { class: "text", text: "Sign off and choose NEW MEMBER to join. It's free." })));
  return true;
}
async function mail() {
  const body = frame("MESSAGE CENTER", { jump: "MAIL", prompt: "Choose a folder, or W to write a message" });
  if (membersOnly(body, "Mail")) return;
  const d = await api("/api/mail/folder/inbox");
  state.unread = d.unread;
  const items = [{ text: "Inbox", meta: `${d.messages.length} messages, ${d.unread} new`, action: () => go("folder/inbox") },
    { text: "Write a message", action: () => go("compose") }, { text: "Sent messages", action: () => go("folder/sent") },
    { text: "Drafts", action: () => go("folder/drafts") }, { text: "Search your mail", action: async () => { const q = await promptBox("SEARCH", "Find messages containing:"); if (q) go(`folder/inbox?q=${encodeURIComponent(q)}`); } },
    { text: "Member directory", action: () => go("directory") }];
  body.append(h("div", { class: "row" }, sectionIcon("mail", 3), h("div", { class: "grow" },
    h("div", { class: "h1", text: `MESSAGES FOR ${state.me.display_name.toUpperCase()}` }),
    h("div", { class: d.unread ? "warn" : "small", text: d.unread ? `You have ${d.unread} new message${d.unread === 1 ? "" : "s"}.` : "No new mail." }),
    h("div", { class: "stripe" }), menuList(items),
    h("div", { class: "small dim", text: `Your member ID is ${state.me.member_id}. Mail you send here reaches members on Telnet and SSH too.`, style: { marginTop: "12px" } }))));
  current.keys.w = () => go("compose");
}
async function mailFolder(arg) {
  const [folder, qs] = arg.split("?");
  const q = new URLSearchParams(qs || "").get("q") || "";
  const body = frame(folder.toUpperCase(), { jump: "MAIL", prompt: "Choose a message   W=write   NEXT/PgDn = next page" });
  if (membersOnly(body, "Mail")) return;
  const d = await api(`/api/mail/folder/${encodeURIComponent(folder)}${q ? `?q=${encodeURIComponent(q)}` : ""}`);
  const per = 14; let page = 0; const pages = Math.max(1, Math.ceil(d.messages.length / per));
  const draw = () => {
    const items = d.messages.slice(page * per, page * per + per).map((m) => ({
      text: `${m.subject || "(no subject)"}`, cls: folder === "inbox" && !m.read ? "unread" : "",
      meta: `${folder === "inbox" ? m.from : `to ${m.to}`}  ${when(m.at)}`, action: () => go(folder === "drafts" ? `compose/draft/${m.id}` : `msg/${m.id}`) }));
    body.replaceChildren(h("div", { class: "row", style: { justifyContent: "space-between" } },
      h("div", { class: "h2", text: `${folder.toUpperCase()}${q ? ` matching "${q}"` : ""}` }), h("div", { class: "small", text: `${d.messages.length} of ${d.limit} - page ${page + 1}/${pages}` })),
      items.length ? menuList(items) : h("div", { class: "small", text: "This folder is empty." }));
  };
  current.next = () => { if (page < pages - 1) { page++; draw(); } };
  current.prev = () => { if (page > 0) { page--; draw(); } };
  current.keys.w = () => go("compose");
  draw();
}
async function mailMsg(id) {
  const m = await api(`/api/mail/msg/${encodeURIComponent(id)}`);
  const body = frame("READ MESSAGE", { jump: "MAIL", prompt: "R=reply   F=forward   D=delete" });
  body.append(h("div", { class: "panel" },
    h("table", { class: "grid", style: { color: EGA.black } }, h("tbody", {},
      h("tr", {}, h("td", { text: "From:", style: { fontWeight: 900 } }), h("td", { text: `${m.from_name} (${m.from})` })),
      h("tr", {}, h("td", { text: "To:", style: { fontWeight: 900 } }), h("td", { text: m.to })),
      h("tr", {}, h("td", { text: "Date:", style: { fontWeight: 900 } }), h("td", { text: when(m.at) })),
      h("tr", {}, h("td", { text: "Subject:", style: { fontWeight: 900 } }), h("td", { text: m.subject })))),
    h("div", { class: "stripe" }),
    h("div", { class: "text scroll", text: m.body, style: { height: "128px" } })),
    h("div", { class: "row", style: { marginTop: "6px" } },
      h("button", { class: "btn", type: "button", text: "REPLY", onclick: () => current.keys.r() }), h("button", { class: "btn", type: "button", text: "FORWARD", onclick: () => current.keys.f() }),
      h("button", { class: "btn", type: "button", text: "DELETE", onclick: () => current.keys.d() })));
  const quote = (s) => s.split("\n").map((l) => `> ${l}`).join("\n");
  current.keys.r = () => { sessionStorage.setItem("compose", JSON.stringify({ to: m.from, subject: m.subject.startsWith("Re:") ? m.subject : `Re: ${m.subject}`, body: `\n\n${m.from_name} wrote:\n${quote(m.body)}` })); go("compose/prefill"); };
  current.keys.f = () => { sessionStorage.setItem("compose", JSON.stringify({ to: "", subject: `Fwd: ${m.subject}`, body: `\n\n--- Forwarded message from ${m.from_name} (${m.from}) ---\n${m.body}` })); go("compose/prefill"); };
  current.keys.d = async () => { if (await confirmBox("DELETE", "Delete this message?")) { await guard(() => api("/api/mail/delete", { id: m.id })); back(); } };
  refreshMe().catch(() => {});
}
async function compose(arg) {
  const body = frame("WRITE A MESSAGE", { jump: "WRITE", ad: false, prompt: "Address with member IDs (up to 5, separated by spaces)" });
  if (membersOnly(body, "Mail")) return;
  let pre = { to: "", subject: "", body: "" }, draftId = null;
  if (arg === "prefill") { try { pre = JSON.parse(sessionStorage.getItem("compose") || "{}"); } catch { /* empty */ } sessionStorage.removeItem("compose"); }
  if (arg && arg.startsWith("draft/")) { draftId = parseInt(arg.slice(6), 10); const m = await api(`/api/mail/msg/${draftId}`); pre = { to: m.to, subject: m.subject, body: m.body }; }
  const to = h("input", { class: "field", value: pre.to || "", maxlength: 80, style: { width: "300px", textTransform: "uppercase" }, "aria-label": "To" });
  const subj = h("input", { class: "field", value: pre.subject || "", maxlength: 60, style: { width: "100%" }, "aria-label": "Subject" });
  const text = h("textarea", { class: "field", rows: 12, maxlength: 8000, style: { width: "100%", height: "220px" }, "aria-label": "Message" });
  text.value = pre.body || "";
  const msg = h("div", { class: "warn small", role: "alert" });
  const send = () => guard(async () => { const r = await api("/api/mail/send", { to: to.value, subject: subj.value, body: text.value, draft_id: draftId }); await alertBox("SENT", `Your message was delivered to ${r.delivered.join(", ")}.`); back(); });
  const save = () => guard(async () => { const r = await api("/api/mail/draft", { to: to.value, subject: subj.value, body: text.value, draft_id: draftId }); draftId = r.draft_id; msg.textContent = "Draft saved."; });
  body.append(h("div", { class: "row", style: { alignItems: "center" } }, h("label", { class: "lbl", text: "To:", style: { margin: 0, width: "70px" } }), to,
      h("button", { class: "btn small", type: "button", text: "DIRECTORY", onclick: async () => { const q = await promptBox("DIRECTORY", "Find a member by name or ID:"); if (q === null) return; const r = await guard(() => api(`/api/directory?q=${encodeURIComponent(q)}`)); if (!r) return; alertBox("DIRECTORY", r.members.slice(0, 12).map((x) => `${x.member_id}  ${x.display_name}`).join("\n") || "No members found."); } })),
    h("div", { class: "row", style: { alignItems: "center", marginTop: "4px" } }, h("label", { class: "lbl", text: "Subject:", style: { margin: 0, width: "70px" } }), subj),
    h("div", { style: { marginTop: "6px" } }, text), msg,
    h("div", { class: "row", style: { marginTop: "6px" } }, h("button", { class: "btn yellow", type: "button", text: "SEND", onclick: send }),
      h("button", { class: "btn", type: "button", text: "SAVE DRAFT", onclick: save }), h("button", { class: "btn", type: "button", text: "CANCEL", onclick: () => back() })));
  setTimeout(() => (pre.to ? text : to).focus(), 0);
}
async function directory() {
  const body = frame("MEMBER DIRECTORY", { jump: "DIRECTORY", prompt: "F=find   click a member to see their profile" });
  if (membersOnly(body, "The directory")) return;
  const d = await api("/api/directory");
  body.append(menuList(d.members.slice(0, 15).map((m) => ({ text: m.display_name, label: m.member_id, action: () => go(`profile/${m.member_id}`) }))));
  current.keys.f = async () => { const q = await promptBox("DIRECTORY", "Name or member ID:"); if (q === null) return; const r = await api(`/api/directory?q=${encodeURIComponent(q)}`);
    body.replaceChildren(menuList(r.members.slice(0, 15).map((m) => ({ text: m.display_name, label: m.member_id, action: () => go(`profile/${m.member_id}`) })))); };
}
async function profile(mid) {
  const p = await api(`/api/members/${encodeURIComponent(mid)}`);
  const body = frame("MEMBER PROFILE", { jump: "DIRECTORY", prompt: "W=write to this member" });
  body.append(h("div", { class: "panel" }, h("div", { class: "row" }, sectionIcon("member", 3), h("div", {},
    h("div", { class: "h1", text: p.display_name }), h("div", { text: `Member ID ${p.member_id}  -  ${p.role}` }),
    h("div", { class: "small", text: `Member since ${new Date(p.since).toLocaleDateString()}` }), p.location ? h("div", { class: "small", text: `Location: ${p.location}` }) : null)),
    p.profile ? h("div", { class: "text", text: p.profile, style: { marginTop: "8px" } }) : null));
  current.keys.w = () => { sessionStorage.setItem("compose", JSON.stringify({ to: p.member_id, subject: "", body: "" })); go("compose/prefill"); };
}

// ---------------------------------------------------------------------------------------------
// bulletin boards
async function boards() {
  const body = frame("BULLETIN BOARDS", { jump: "BOARDS", prompt: "Choose a board" });
  const d = await api("/api/boards");
  body.append(h("div", { class: "row", style: { alignItems: "center" } }, sectionIcon("boards", 2), h("div", { class: "h1", text: "MEMBER BULLETIN BOARDS" })),
    menuList(d.boards.map((b) => ({ text: b.name, meta: `${b.topics} topics, ${b.posts} notes`, title: b.description, action: () => go(`board/${b.id}`) })), { two: false }));
  const ul = body.querySelector(".list"); if (ul) Object.assign(ul.style, { columnCount: 2, columnGap: "14px", fontSize: "14px" });
}
async function board(arg) {
  const [id, qs] = arg.split("?");
  const q = new URLSearchParams(qs || "").get("q") || "";
  const d = await api(`/api/boards/${encodeURIComponent(id)}${q ? `?q=${encodeURIComponent(q)}` : ""}`);
  const body = frame(d.board.name.toUpperCase(), { jump: "BOARDS", prompt: "Choose a topic   W=write a new topic   S=search   * = new notes" });
  const per = 13; let page = 0; const pages = Math.max(1, Math.ceil(d.topics.length / per));
  const draw = () => {
    const items = d.topics.slice(page * per, page * per + per).map((tp) => ({ text: `${tp.unread ? "* " : ""}${tp.pinned ? "[PINNED] " : ""}${tp.locked ? "[CLOSED] " : ""}${tp.subject}`,
      cls: tp.unread ? "unread" : "", meta: `${tp.notes} - ${tp.author} - ${when(tp.last)}`, action: () => go(`topic/${tp.id}`) }));
    body.replaceChildren(h("div", { class: "small yellow", text: (q ? `Topics matching "${q}". ` : "") + d.board.description + `   (page ${page + 1}/${pages})` }),
      items.length ? menuList(items) : h("div", { class: "panel", style: { marginTop: "16px" } }, h("div", { class: "text", text: "No topics yet. Press W to start one!" })));
  };
  current.next = () => { if (page < pages - 1) { page++; draw(); } };
  current.prev = () => { if (page > 0) { page--; draw(); } };
  current.keys.w = () => writeBox("NEW TOPIC", true, async (subject, text) => { const r = await api(`/api/boards/${d.board.id}/topics`, { subject, body: text }); go(`topic/${r.topic_id}`, { replace: true }); });
  current.keys.s = async () => { const s = await promptBox("SEARCH", "Find topics containing:"); if (s) go(`board/${d.board.id}?q=${encodeURIComponent(s)}`); };
  draw();
}
async function writeBox(title, withSubject, submit) {
  if (!isMember()) return alertBox(title, "Posting is for members. Sign off and choose NEW MEMBER to join.");
  const subj = h("input", { class: "field", maxlength: 60, style: { width: "100%" }, "aria-label": "Subject" });
  const text = h("textarea", { class: "field", maxlength: 8000, style: { width: "100%", height: "150px" }, "aria-label": "Message" });
  const body = h("div", {}, withSubject ? h("label", { class: "lbl", text: "Subject" }) : null, withSubject ? subj : null, h("label", { class: "lbl", text: "Your note" }), text);
  const ok = await dialog(title, body, [["POST", true], ["Cancel", false]], { focus: withSubject ? subj : text });
  if (ok) await guard(() => submit(subj.value, text.value));
}
async function topic(id) {
  const d = await api(`/api/topics/${encodeURIComponent(id)}`);
  const body = frame(d.board.name.toUpperCase(), { jump: "BOARDS", prompt: `R=reply${d.moderator ? "   K=pin   C=close   Z=delete topic   (click a note to hide/restore)" : ""}   NEXT=more notes` });
  const per = 3; let page = 0; const pages = Math.max(1, Math.ceil(d.posts.length / per));
  const draw = () => {
    const box = h("div", { class: "col" });
    d.posts.slice(page * per, page * per + per).forEach((p) => box.append(h("div", { class: "panel", style: { padding: "4px 8px", cursor: d.moderator ? "pointer" : "default" },
      onclick: d.moderator ? async () => { if (await confirmBox("MODERATE", p.deleted ? "Restore this note?" : "Hide this note from members?")) { await guard(() => api(`/api/posts/${p.id}/moderate`, { deleted: !p.deleted })); render(state.route); } } : null },
      h("div", { class: "row", style: { justifyContent: "space-between" } }, h("span", { style: { fontWeight: 900, color: EGA.blue }, text: `#${p.number}  ${p.author_name} (${p.author})` }), h("span", { class: "small", text: when(p.at) })),
      h("div", { class: "text", text: p.deleted ? `(This note was removed by a moderator.)${d.moderator && p.body ? `\n${p.body}` : ""}` : p.body, style: { maxHeight: "60px", overflow: "hidden", fontSize: "14px", lineHeight: "17px" } }))));
    body.replaceChildren(h("div", { class: "row", style: { justifyContent: "space-between" } }, h("div", { class: "h2", text: d.topic.subject }),
      h("div", { class: "small", text: `${d.topic.pinned ? "PINNED  " : ""}${d.topic.locked ? "CLOSED  " : ""}notes ${page * per + 1}-${Math.min(d.posts.length, page * per + per)} of ${d.posts.length}` })), box);
  };
  current.next = () => { if (page < pages - 1) { page++; draw(); } };
  current.prev = () => { if (page > 0) { page--; draw(); } };
  current.keys.r = () => d.topic.locked ? alertBox("REPLY", "This topic is closed to new replies.") : writeBox("REPLY", false, async (_s, text) => { await api(`/api/topics/${d.topic.id}/reply`, { body: text }); render(state.route); });
  if (d.moderator) {
    current.keys.k = () => guard(async () => { await api(`/api/topics/${d.topic.id}/flags`, { pinned: !d.topic.pinned }); render(state.route); });
    current.keys.c = () => guard(async () => { await api(`/api/topics/${d.topic.id}/flags`, { locked: !d.topic.locked }); render(state.route); });
    current.keys.z = async () => { if (await confirmBox("DELETE TOPIC", "Delete this whole topic?")) { await guard(() => api(`/api/topics/${d.topic.id}/delete`, {})); back(); } };
  }
  page = Math.max(0, pages - 1);
  draw();
}

// ---------------------------------------------------------------------------------------------
// shopping (simulation)
async function shop() {
  const body = frame("SHOPPING", { jump: "SHOP", prompt: "Choose a department   C=your cart   O=your orders" });
  const d = await api("/api/shop");
  const grid = h("div", { class: "tiles" });
  const items = d.departments.map((x) => ({ text: x.name, action: () => go(`dept/${x.key}`) }));
  d.departments.forEach((x, i) => grid.append(h("div", { class: "tile", role: "button", tabindex: "0", onclick: items[i].action }, productArt(x.key, 1), h("div", { class: "tl", text: `${i + 1} ${x.name.toUpperCase()}` }))));
  body.append(h("div", { class: "notice", text: "SIMULATION - no real products, payments or deliveries" }), h("div", { class: "h1", text: "THE ELECTRONIC MALL", style: { marginTop: "6px" } }), grid);
  current.menu = { items, ul: grid, sel: -1, typed: "" };
  current.keys.c = () => go("cart"); current.keys.o = () => go("orders");
}
async function department(key) {
  const d = await api(`/api/shop/${encodeURIComponent(key)}`);
  const body = frame(d.name.toUpperCase(), { jump: "SHOP", prompt: "NEXT/BACK through the catalog   A=add to cart   C=cart" });
  let i = 0;
  const draw = () => {
    const p = d.products[i];
    if (!p) { body.replaceChildren(h("div", { text: "This department is empty." })); return; }
    body.replaceChildren(h("div", { class: "notice", text: "SIMULATED CATALOG - fictional products" }),
      h("div", { class: "row", style: { marginTop: "8px" } }, h("div", { class: "panel", style: { padding: "4px" } }, productArt(key, 3)),
        h("div", { class: "grow col" }, h("div", { class: "h1", text: p.name }), h("div", { class: "small dim", text: `Item ${p.sku}` }),
          h("div", { class: "text", text: p.description }), h("div", { class: "wx-temp", text: money(p.price_cents), style: { color: EGA.yellow, fontSize: "30px" } }),
          h("div", { class: "row" }, h("button", { class: "btn yellow", type: "button", text: "ADD TO CART", onclick: () => current.keys.a() }), h("button", { class: "btn", type: "button", text: "VIEW CART", onclick: () => go("cart") })),
          h("div", { class: "small", text: `Product ${i + 1} of ${d.products.length}` }))));
  };
  current.next = () => { i = (i + 1) % d.products.length; draw(); };
  current.prev = () => { i = (i - 1 + d.products.length) % d.products.length; draw(); };
  current.keys.a = () => guard(async () => { if (!isMember()) throw new Error("Shopping is for members."); await api("/api/cart/add", { product_id: d.products[i].id, qty: 1 }); await alertBox("CART", `${d.products[i].name} was added to your cart.`); });
  current.keys.c = () => go("cart");
  draw();
}
async function cart() {
  const body = frame("YOUR CART", { jump: "CART", prompt: "O=place a simulated order   click an item to remove it" });
  if (membersOnly(body, "Shopping")) return;
  const d = await api("/api/cart");
  const total = d.items.reduce((s, x) => s + x.qty * x.price_cents, 0);
  const tb = h("tbody");
  d.items.forEach((x) => tb.append(h("tr", { style: { cursor: "pointer" }, onclick: async () => { if (await confirmBox("CART", `Remove ${x.name}?`)) { await guard(() => api("/api/cart/remove", { product_id: x.product_id })); render(state.route); } } },
    h("td", { text: x.name }), h("td", { class: "r", text: x.qty }), h("td", { class: "r", text: money(x.price_cents * x.qty) }))));
  body.append(h("div", { class: "notice", text: "SIMULATION - no money changes hands" }),
    d.items.length ? h("table", { class: "grid", style: { marginTop: "6px" } }, h("thead", {}, h("tr", {}, h("th", { text: "Item" }), h("th", { class: "r", text: "Qty" }), h("th", { class: "r", text: "Price" }))), tb) : h("div", { class: "h2", text: "Your cart is empty." }),
    h("div", { class: "h2", text: `Subtotal ${money(total)}   Shipping: standard ${money(d.shipping.standard)} / express ${money(d.shipping.express)}` }));
  current.keys.o = async () => { if (!d.items.length) return alertBox("ORDER", "Your cart is empty.");
    const ship = await dialog("SHIPPING", h("div", { text: "How should we (pretend to) ship it?" }), [["Standard", "standard"], ["Express", "express"], ["Cancel", null]]); if (!ship) return;
    const r = await guard(() => api("/api/checkout", { ship })); if (!r) return;
    await alertBox("ORDER PLACED", `Simulated order #${r.order_id} for ${money(r.total_cents)} has been "placed". Nothing will be charged or shipped - this is a simulation.`); go("orders", { replace: true }); };
}
async function orders() {
  const body = frame("YOUR ORDERS", { jump: "SHOP" });
  if (membersOnly(body, "Shopping")) return;
  const d = await api("/api/orders");
  body.append(h("div", { class: "notice", text: "SIMULATED ORDERS" }), d.orders.length ? menuList(d.orders.map((o) => ({ text: `Order #${o.id}  ${money(o.total_cents)}  (${o.ship})`, meta: when(o.at),
    action: () => alertBox(`ORDER #${o.id}`, (o.items || []).map((x) => `${x.qty} x ${x.name}  ${money(x.price_cents * x.qty)}`).join("\n")) }))) : h("div", { class: "h2", text: "No orders yet." }));
}

// ---------------------------------------------------------------------------------------------
// games
async function games() {
  const body = frame("GAME ROOM", { jump: "GAMES", prompt: "Choose a game   S=high scores" });
  const d = await api("/api/games");
  body.append(h("div", { class: "row" }, sectionIcon("games", 3), h("div", { class: "grow" }, h("div", { class: "h1", text: "THE GAME ROOM" }),
    h("div", { class: "small", text: "High scores are shared with members playing over Telnet and SSH." }), h("div", { class: "stripe" }),
    menuList(d.games.map((g) => ({ text: g.name + (g.key === d.featured ? "  (featured)" : ""), meta: g.description, action: () => go(`game/${g.key}`) }))))));
  current.keys.s = () => go("scores/maze");
}
async function scores(game) {
  const [g, day] = game.split("/");
  const d = await api(`/api/scores/${encodeURIComponent(g)}${day ? `?day=${day}` : ""}`);
  const body = frame("HIGH SCORES", { jump: "SCOREBOARD", prompt: "NEXT = next game's scores" });
  const tb = h("tbody");
  d.scores.forEach((s, i) => tb.append(h("tr", {}, h("td", { class: "r", text: i + 1 }), h("td", { text: s.name }), h("td", { text: s.member_id, class: "dim" }), h("td", { class: "r", text: s.score, style: { color: EGA.yellow, fontWeight: 900 } }), h("td", { class: "dim", text: s.detail }))));
  body.append(h("div", { class: "h1", text: `${d.name.toUpperCase()}${d.day ? ` - ${d.day}` : ""}` }),
    d.scores.length ? h("table", { class: "grid" }, tb) : h("div", { class: "h2", text: "No scores yet. Be the first!" }));
  const order = ["maze", "daily", "trivia", "hangman", "scramble", "blackjack", "checkers"];
  current.next = () => go(`scores/${order[(order.indexOf(g) + 1) % order.length]}`, { replace: true });
}
async function game(kind) {
  const names = { maze: "THE MIDNIGHT LABYRINTH", trivia: "TRIVIA", daily: "DAILY CHALLENGE", hangman: "HANGMAN", scramble: "WORD SCRAMBLE", blackjack: "BLACKJACK", checkers: "CHECKERS" };
  const body = frame(names[kind] || "GAMES", { jump: kind.toUpperCase(), ad: !["maze", "checkers", "blackjack"].includes(kind), prompt: "" });
  const start = await api(`/api/games/${encodeURIComponent(kind)}/start`, {});
  if (start.already_played) { await alertBox("DAILY CHALLENGE", "You've already played today's challenge. Here's how everyone did!"); go(`scores/daily/${start.day}`, { replace: true }); return; }
  const act = async (data) => { try { return await api(`/api/games/${kind}/act`, data); } catch (e) { setPrompt(e.message); return null; } };
  const finished = (v) => v.final !== null && v.final !== undefined ? (v.recorded ? ` Your score of ${v.final} is on the board.` : ` Score ${v.final} (guests' scores are not recorded).`) : "";
  ({ trivia: quizUI, daily: quizUI, hangman: hangmanUI, scramble: scrambleUI, blackjack: blackjackUI, maze: mazeUI, checkers: checkersUI })[kind](body, start, act, finished, kind);
}
function quizUI(body, v, act, finished, kind) {
  const draw = (v) => {
    body.replaceChildren(h("div", { class: "row", style: { justifyContent: "space-between" } }, h("div", { class: "h1", text: kind === "daily" ? `DAILY CHALLENGE ${v.day}` : "TRIVIA" }), h("div", { class: "h2", text: `SCORE ${v.score}` })));
    if (v.last) body.append(h("div", { class: v.last.right ? "ok" : "warn", text: v.last.right ? "Right!" : `Sorry - the answer was ${v.last.correct}.` }));
    if (v.done) { body.append(h("div", { class: "panel", style: { marginTop: "10px" } }, h("div", { class: "h1", text: "FINAL SCORE: " + v.score }), h("div", { text: finished(v) })),
      h("button", { class: "btn yellow", type: "button", text: "SEE HIGH SCORES", onclick: () => go(kind === "daily" ? `scores/daily/${v.day}` : "scores/trivia"), style: { marginTop: "8px" } })); return; }
    body.append(h("div", { class: "panel", style: { marginTop: "6px" } }, h("div", { class: "small", text: `Question ${v.number} of ${v.total}` }), h("div", { class: "h2", text: v.question.q })),
      menuList(v.question.choices.map((c, i) => ({ text: c, label: "ABCD"[i], action: async () => { const r = await act({ answer: i }); if (r) draw(r); } }))));
    "abcd".split("").forEach((ch, i) => { current.keys[ch] = () => current.menu.items[i]?.action(); });
  };
  draw(v);
}
const GALLOWS = [["", "", "", "", ""], ["", "  O", "", "", ""], ["", "  O", "  |", "", ""], ["", "  O", " /|", "", ""], ["", "  O", " /|\\", "", ""], ["", "  O", " /|\\", " /", ""], ["", "  O", " /|\\", " / \\", ""]];
function hangmanUI(body, v, act, finished) {
  const draw = (v) => {
    const gal = h("div", { class: "gallows", text: [" +---+", ...GALLOWS[v.misses].slice(1).map((l) => (" |" + l.padEnd(5)).replace(/^ \|/, " |")), "===+==="].join("\n").replace(/^ \|(.*)$/gm, (m) => m) });
    const keys = h("div", { class: "keys" });
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("").forEach((ch) => keys.append(h("button", { class: "btn small", type: "button", text: ch, disabled: v.tried.includes(ch) || v.over ? true : null, onclick: async () => { const r = await act({ letter: ch }); if (r) draw(r); } })));
    body.replaceChildren(h("div", { class: "row" }, h("div", { class: "panel blue", style: { width: "140px" } }, gal),
      h("div", { class: "grow col" }, h("div", { class: "word", text: v.over ? v.word.split("").join(" ") : v.pattern }), h("div", { text: `Misses left: ${v.max_misses - v.misses}` }), keys,
        v.over ? h("div", { class: "panel yellow" }, h("div", { class: "h2", text: v.over === "won" ? "YOU WIN!" : "SORRY!" }), h("div", { text: `The word was ${v.word}.${finished(v) || (v.over === "won" ? ` Score ${v.score}.` : "")}` }),
          h("button", { class: "btn", type: "button", text: "PLAY AGAIN", onclick: () => render(state.route) })) : null)));
    current.keys = {};
    if (!v.over) "abcdefghijklmnopqrstuvwxyz".split("").forEach((ch) => { current.keys[ch] = async () => { const r = await act({ letter: ch }); if (r) draw(r); }; });
  };
  draw(v);
}
function scrambleUI(body, v, act, finished) {
  const draw = (v) => {
    const inp = h("input", { class: "field", maxlength: 20, style: { width: "200px", textTransform: "uppercase" }, "aria-label": "Your guess" });
    const submit = async (e) => { e.preventDefault(); const r = await act({ guess: inp.value }); if (r) draw(r); };
    body.replaceChildren(h("div", { class: "row", style: { justifyContent: "space-between" } }, h("div", { class: "h1", text: "WORD SCRAMBLE" }), h("div", { class: "h2", text: `SCORE ${v.score}` })),
      v.last ? h("div", { class: v.last.right ? "ok" : "warn", text: v.last.right ? `Right! ${v.last.word} is worth ${v.last.points}.` : v.last.word ? `The word was ${v.last.word}.` : `Not quite. ${v.last.tries_left} tries left.` }) : null,
      v.done ? h("div", { class: "panel", style: { marginTop: "10px" } }, h("div", { class: "h1", text: `FINAL SCORE: ${v.score}` }), h("div", { text: finished(v) }))
        : h("form", { onsubmit: submit, class: "col", style: { marginTop: "20px", alignItems: "center" } }, h("div", { class: "small", text: `Word ${v.number} of ${v.total} - ${v.tries_left} tries left` }),
          h("div", { class: "word", text: v.letters }), inp, h("button", { class: "btn yellow", type: "submit", text: "GUESS" })));
    if (!v.done) setTimeout(() => inp.focus(), 0);
  };
  draw(v);
}
function blackjackUI(body, v, act, finished) {
  const draw = (v) => {
    const hand = (cards, hidden) => { const box = h("div", { class: "cards" }); cards.forEach((c) => box.append(cardArt(c[0], c[1], false, 1))); if (hidden) box.append(cardArt("", "", true, 1)); return box; };
    const bet = h("input", { class: "field", value: String(Math.min(50, v.chips)), maxlength: 6, style: { width: "80px" }, "aria-label": "Bet" });
    const table = h("div", { style: { background: EGA.green, border: `3px solid ${EGA.brown}`, padding: "10px", height: "300px" } },
      h("div", { class: "row", style: { justifyContent: "space-between" } }, h("div", { class: "h2", text: "DEALER", style: { color: EGA.white } }), h("div", { class: "h2", text: `CHIPS ${v.chips}`, style: { color: EGA.yellow } })),
      hand(v.dealer, v.dealer_hidden), h("div", { text: v.dealer_value != null ? `Dealer shows ${v.dealer_value}` : "" }),
      h("div", { class: "h2", text: "YOUR HAND", style: { color: EGA.white, marginTop: "10px" } }), hand(v.player, false), h("div", { text: v.player.length ? `You have ${v.player_value}` : "" }),
      h("div", { class: "panel yellow", style: { marginTop: "8px", padding: "3px 6px" } }, h("div", { text: v.message + (v.final != null ? finished(v) : ""), style: { fontWeight: 900 } })),
      h("div", { class: "row", style: { marginTop: "8px", alignItems: "center" } },
        ...(v.phase === "play" ? [h("button", { class: "btn yellow", type: "button", text: "HIT", onclick: () => go2({ action: "hit" }) }), h("button", { class: "btn", type: "button", text: "STAND", onclick: () => go2({ action: "stand" }) }),
          v.can_double ? h("button", { class: "btn", type: "button", text: "DOUBLE", onclick: () => go2({ action: "double" }) }) : null]
          : [h("span", { text: "Bet:" }), bet, h("button", { class: "btn yellow", type: "button", text: "DEAL", onclick: () => go2({ action: "deal", bet: parseInt(bet.value, 10) }) }),
            h("button", { class: "btn", type: "button", text: "CASH OUT", onclick: () => go2({ action: "leave" }) })])));
    body.replaceChildren(table);
    current.keys = v.phase === "play" ? { h: () => go2({ action: "hit" }), s: () => go2({ action: "stand" }), d: () => go2({ action: "double" }) } : {};
  };
  const go2 = async (data) => { const r = await act(data); if (!r) return; if (data.action === "leave") { await alertBox("BLACKJACK", `You leave the table with ${r.chips} chips.${finished(r)}`); back(); return; } draw(r); };
  draw(v);
}
function mazeUI(body, v, act, finished) {
  const VW = 320, VH = 200;
  const [view, g] = pixelCanvas(VW, VH, 1.5, "First-person view of the labyrinth");
  const [map, mg] = pixelCanvas(84, 84, 1.5, "Map of the squares you have visited");
  const info = h("div", { class: "col small" });
  const msg = h("div", { class: "h2", style: { minHeight: "20px" } });
  body.replaceChildren(h("div", { class: "row" }, h("div", { style: { border: `2px solid ${EGA.lgray}` } }, view), h("div", { class: "col" }, h("div", { class: "h2", text: "THE MIDNIGHT LABYRINTH" }), info, map,
    h("div", { class: "row", style: { gap: "3px" } }, h("button", { class: "btn small", type: "button", text: "←", "aria-label": "Turn left", onclick: () => move("left") }), h("button", { class: "btn small", type: "button", text: "↑", "aria-label": "Forward", onclick: () => move("forward") }),
      h("button", { class: "btn small", type: "button", text: "↓", "aria-label": "Step back", onclick: () => move("back") }), h("button", { class: "btn small", type: "button", text: "→", "aria-label": "Turn right", onclick: () => move("right") })))), msg);
  setPrompt("Arrow keys or W A S D to move.  Find the golden door on each of five levels.");
  const DX = [0, 1, 0, -1], DY = [-1, 0, 1, 0], NAMES = ["NORTH", "EAST", "SOUTH", "WEST"];
  const wall = (s, x, y, d) => (x < 0 || y < 0 || x >= s.width || y >= s.height) ? true : !!(s.walls[y][x] & (1 << d));
  const drawView = (s) => {
    g.fillStyle = EGA.black; g.fillRect(0, 0, VW, VH);
    for (let i = 0; i < VH / 2; i += 4) { g.fillStyle = i % 8 ? EGA.black : EGA.blue; g.fillRect(0, i, VW, 1); }
    g.fillStyle = EGA.dgray; g.fillRect(0, VH / 2, VW, VH / 2);
    const rect = (d) => { const f = [1, 0.62, 0.38, 0.23, 0.14, 0.08][d]; const w = VW * f, hh = VH * f; return [(VW - w) / 2, (VH - hh) / 2, (VW + w) / 2, (VH + hh) / 2]; };
    let x = s.x, y = s.y; const f = s.facing, left = (f + 3) % 4, right = (f + 1) % 4;
    for (let d = 0; d < 5; d++) {
      const [x0, y0, x1, y1] = rect(d), [nx0, ny0, nx1, ny1] = rect(d + 1);
      const shade = [EGA.cyan, EGA.cyan, EGA.blue, EGA.blue, EGA.blue][d];
      const poly = (pts, col, edge) => { g.fillStyle = col; g.beginPath(); pts.forEach(([a, b], i) => i ? g.lineTo(a, b) : g.moveTo(a, b)); g.closePath(); g.fill(); g.strokeStyle = edge; g.stroke(); };
      if (wall(s, x, y, left)) poly([[x0, y0], [nx0, ny0], [nx0, ny1], [x0, y1]], shade, EGA.white);
      else poly([[x0, ny0], [nx0, ny0], [nx0, ny1], [x0, ny1]], EGA.black, EGA.dgray);
      if (wall(s, x, y, right)) poly([[x1, y0], [nx1, ny0], [nx1, ny1], [x1, y1]], shade, EGA.white);
      else poly([[nx1, ny0], [x1, ny0], [x1, ny1], [nx1, ny1]], EGA.black, EGA.dgray);
      if (wall(s, x, y, f)) { poly([[nx0, ny0], [nx1, ny0], [nx1, ny1], [nx0, ny1]], d === 0 ? EGA.lcyan : shade, EGA.white); break; }
      x += DX[f]; y += DY[f];
      if (x === s.goal[0] && y === s.goal[1]) { const [a0, b0, a1, b1] = rect(d + 1); const w = (a1 - a0) * 0.4; g.fillStyle = EGA.yellow; g.fillRect((a0 + a1) / 2 - w / 2, b0 + (b1 - b0) * 0.2, w, (b1 - b0) * 0.8); g.fillStyle = EGA.brown; g.fillRect((a0 + a1) / 2 + w * 0.25, b0 + (b1 - b0) * 0.6, 3, 3); }
    }
  };
  const drawMap = (s) => {
    const cell = Math.floor(80 / Math.max(s.width, s.height));
    mg.fillStyle = EGA.black; mg.fillRect(0, 0, 84, 84);
    s.visited.forEach(([vx, vy]) => { mg.fillStyle = EGA.blue; mg.fillRect(2 + vx * cell, 2 + vy * cell, cell, cell);
      mg.fillStyle = EGA.lcyan; for (let d = 0; d < 4; d++) if (wall(s, vx, vy, d)) { const X = 2 + vx * cell, Y = 2 + vy * cell; if (d === 0) mg.fillRect(X, Y, cell, 1); if (d === 2) mg.fillRect(X, Y + cell - 1, cell, 1); if (d === 3) mg.fillRect(X, Y, 1, cell); if (d === 1) mg.fillRect(X + cell - 1, Y, 1, cell); } });
    mg.fillStyle = EGA.yellow; mg.fillRect(2 + s.x * cell + cell / 4, 2 + s.y * cell + cell / 4, Math.max(2, cell / 2), Math.max(2, cell / 2));
  };
  const draw = (s) => {
    drawView(s); drawMap(s);
    info.replaceChildren(...[`LEVEL ${s.level} of ${s.levels}`, `FACING ${NAMES[s.facing]}`, `STEPS ${s.steps}  TOTAL ${s.total}`, `SIZE ${s.width} x ${s.height}`].map((x) => h("div", { text: x })));
    msg.textContent = s.finished ? `${s.message} Score ${s.score}.${finished(s)}` : s.message;
  };
  let busy = false;
  const move = async (a) => { if (busy) return; busy = true; const r = await act({ action: a }); busy = false; if (r) draw(r); };
  current.keys = { arrowup: () => move("forward"), w: () => move("forward"), arrowdown: () => move("back"), s: () => move("back"), arrowleft: () => move("left"), a: () => move("left"), arrowright: () => move("right"), d: () => move("right") };
  draw(v);
}
function checkersUI(body, v, act, finished) {
  const S = 34;
  const [cv, g] = pixelCanvas(S * 8, S * 8, 1, "Checkers board");
  cv.classList.add("board8");
  const msg = h("div", { class: "h2" }); const hist = h("div", { class: "small" });
  let state2 = v, picked = [];
  const sq = (r, c) => `${"abcdefgh"[c]}${8 - r}`;
  const draw = () => {
    for (let r = 0; r < 8; r++) for (let c = 0; c < 8; c++) {
      g.fillStyle = (r + c) % 2 ? EGA.green : EGA.yellow; g.fillRect(c * S, r * S, S, S);
      const p = state2.board[`${r},${c}`];
      if (picked.some(([pr, pc]) => pr === r && pc === c)) { g.fillStyle = EGA.lcyan; g.fillRect(c * S + 2, r * S + 2, S - 4, S - 4); }
      if (p) { g.fillStyle = EGA.black; g.beginPath(); g.arc(c * S + S / 2 + 1, r * S + S / 2 + 2, S / 2 - 4, 0, 7); g.fill();
        g.fillStyle = p.toLowerCase() === "b" ? EGA.dgray : EGA.red; g.beginPath(); g.arc(c * S + S / 2, r * S + S / 2, S / 2 - 5, 0, 7); g.fill();
        if (p === p.toUpperCase()) { g.fillStyle = EGA.yellow; g.fillRect(c * S + S / 2 - 5, r * S + S / 2 - 3, 10, 6); } }
    }
    g.fillStyle = EGA.white; g.font = "10px monospace";
    for (let i = 0; i < 8; i++) { g.fillText(String(8 - i), 2, i * S + 11); g.fillText("abcdefgh"[i], i * S + S - 8, 8 * S - 3); }
    msg.textContent = state2.message + (state2.final != null ? finished(state2) : "");
    hist.textContent = state2.history.length ? `Moves: ${state2.history.join("  ")}` : "";
  };
  cv.addEventListener("click", async (e) => {
    if (state2.winner) return;
    const rect = cv.getBoundingClientRect();
    const c = Math.floor((e.clientX - rect.left) / rect.width * 8), r = Math.floor((e.clientY - rect.top) / rect.height * 8);
    picked.push([r, c]);
    const path = picked.map(([a, b]) => sq(a, b)).join("-");
    const legal = state2.legal.map((m) => m.replace(/x/g, "-"));
    if (legal.includes(path) && !legal.some((m) => m.startsWith(path + "-"))) {
      picked = []; const res = await act({ move: path }); if (res) state2 = res;
    } else if (!legal.some((m) => m.startsWith(path))) { picked = picked.length > 1 ? [[r, c]] : []; if (picked.length && !legal.some((m) => m.startsWith(sq(r, c)))) picked = []; }
    draw();
  });
  body.replaceChildren(h("div", { class: "row" }, cv, h("div", { class: "col grow" }, h("div", { class: "h1", text: "CHECKERS" }), h("div", { class: "small", text: "You are black (gray pieces) and move up the board. Click a piece, then the square to move to. For a multiple jump, click each landing square." }),
    msg, hist, h("button", { class: "btn", type: "button", style: { alignSelf: "flex-start" }, text: "RESIGN", onclick: async () => { const r = await act({ action: "resign" }); if (r) { state2 = r; draw(); } } }),
    h("button", { class: "btn", type: "button", style: { alignSelf: "flex-start" }, text: "NEW GAME", onclick: () => render(state.route) }),
    h("div", { class: "small dim", text: "Play other members from a Telnet or SSH session (JUMP CHECKERS)." }))));
  draw();
}

// ---------------------------------------------------------------------------------------------
// ads, member services, service pages, help, sysop
async function adPage(id) {
  const a = await api(`/api/ads/${encodeURIComponent(id)}`);
  const body = frame("ADVERTISEMENT", { jump: "LOOK" });
  body.append(h("div", { class: "row" }, h("div", { class: "panel", style: { padding: "2px" } }, adArt(a.category, 2)),
    h("div", { class: "grow col" }, h("div", { class: "h1", text: a.headline }), h("div", { class: "yellow", text: a.tagline }), h("div", { class: "small dim", text: `${a.advertiser} - a fictional advertiser` }))),
    h("div", { class: "panel", style: { marginTop: "8px" } }, h("div", { class: "text", text: a.body || "" })));
}
async function member() {
  const body = frame("MEMBER SERVICES", { jump: "MEMBER", prompt: "Choose a service" });
  const g = state.me?.guest;
  const items = [{ text: "Your account and sign-on history", action: () => go("account") }, { text: "Change your password", action: () => go("password") },
    { text: "Change your display name", action: async () => { const n = await promptBox("DISPLAY NAME", "New display name:", state.me.display_name, { max: 40 }); if (!n) return; await guard(async () => { await api("/api/account", { display_name: n }); await refreshMe(); await alertBox("DISPLAY NAME", "Changed."); }); } },
    { text: "Set your weather location", action: async () => { const q = await promptBox("LOCATION", "ZIP code or city:", state.me.location || ""); if (!q) return; await guard(async () => { const r = await api("/api/weather/location", { q }); await refreshMe(); await alertBox("LOCATION", `Your location is now ${r.place}.`); }); } },
    { text: `Information mode: ${state.me.mode === "historical" ? "HISTORICAL (1990)" : "LIVE"}`, meta: "switch", action: () => guard(async () => { await api("/api/account", { info_mode: state.me.mode === "historical" ? "live" : "historical" }); await refreshMe(); render(state.route); }) },
    { text: "Member directory", action: () => go("directory") }, { text: "Service announcements", action: () => go("announcements") },
    { text: "Service statistics", action: () => go("stats") }, { text: "About this service", action: () => go("about") }];
  body.append(h("div", { class: "row" }, sectionIcon("member", 3), h("div", { class: "grow" }, h("div", { class: "h1", text: g ? "GUEST VISITOR" : `${state.me.display_name} - ${state.me.member_id}` }),
    h("div", { class: "stripe" }), g ? h("div", { class: "text", text: "Guests can look around. Sign off and choose NEW MEMBER to join." }) : menuList(items))));
}
async function account() {
  const body = frame("YOUR ACCOUNT", { jump: "MEMBER" });
  if (membersOnly(body, "Your account")) return;
  const d = await api("/api/account");
  const tb = h("tbody");
  d.history.forEach((x) => tb.append(h("tr", {}, h("td", { text: when(x.at) }), h("td", { text: x.protocol || "" }), h("td", { text: x.ip || "" }), h("td", { class: x.success ? "ok" : "warn", text: x.success ? "signed on" : "failed" }))));
  body.append(h("div", { class: "panel" }, h("div", { class: "h2", text: `${d.member.display_name}  (${d.member.member_id})` }),
    h("div", { class: "small", text: `Member since ${new Date(d.member.since).toLocaleDateString()} - ${d.session_count} sign-ons - role ${d.member.role} - location ${d.member.location || "not set"}` })),
    h("div", { class: "h2", text: "RECENT SIGN-ONS (all interfaces)" }), h("table", { class: "grid" }, tb));
}
async function changePassword() {
  const body = frame("CHANGE PASSWORD", { jump: "PASSWORD", ad: false });
  if (membersOnly(body, "Passwords")) return;
  const forced = state.me.must_change_password;
  const old = h("input", { class: "field", type: "password", maxlength: 72, autocomplete: "current-password", "aria-label": "Current password" });
  const n1 = h("input", { class: "field", type: "password", maxlength: 72, autocomplete: "new-password", "aria-label": "New password" });
  const n2 = h("input", { class: "field", type: "password", maxlength: 72, autocomplete: "new-password", "aria-label": "New password again" });
  const msg = h("div", { class: "warn", role: "alert" });
  const submit = async (e) => { e.preventDefault(); msg.textContent = "";
    if (n1.value !== n2.value) { msg.textContent = "The new passwords do not match."; return; }
    try { await api("/api/password", { old: old.value, new: n1.value }); await refreshMe(); await alertBox("PASSWORD", "Your password has been changed. Use it everywhere: browser, SSH and Telnet."); go("highlights", { replace: true }); }
    catch (err) { msg.textContent = err.message; } };
  body.append(h("form", { class: "panel", onsubmit: submit, style: { width: "380px", margin: "30px auto" } },
    forced ? h("div", { class: "warn", text: "Your password was reset. Please choose a new one now." }) : null,
    forced ? null : h("label", { class: "lbl", text: "Current password", style: { color: EGA.blue } }), forced ? null : old,
    h("label", { class: "lbl", text: "New password (8 or more characters)", style: { color: EGA.blue } }), n1,
    h("label", { class: "lbl", text: "New password again", style: { color: EGA.blue } }), n2, msg,
    h("div", { style: { marginTop: "8px" } }, h("button", { class: "btn yellow", type: "submit", text: "CHANGE PASSWORD" }))));
  setTimeout(() => (forced ? n1 : old).focus(), 0);
}
async function announcements() {
  const body = frame("ANNOUNCEMENTS", { jump: "ANNOUNCEMENTS" });
  const d = await api("/api/announcements");
  body.append(h("div", { class: "row" }, sectionIcon("service", 2), h("div", { class: "h1", text: "FROM THE SERVICE" })));
  if (!d.announcements.length) body.append(h("div", { class: "text", text: "No announcements right now." }));
  d.announcements.slice(0, 4).forEach((a) => body.append(h("div", { class: "panel", style: { marginTop: "6px", padding: "4px 8px" } },
    h("div", { class: "h2", text: a.title + (a.fictional ? "  (fictional)" : "") }), h("div", { class: "text small", text: a.body, style: { maxHeight: "54px", overflow: "hidden" } }))));
}
async function stats() {
  const body = frame("SERVICE STATISTICS", { jump: "STATS" });
  const d = await api("/api/stats");
  const up = Math.floor(d.uptime_seconds / 3600);
  body.append(h("div", { class: "panel" }, ...[["Members", d.members], ["Board topics", d.topics], ["Board notes", d.posts], ["Mail messages stored", d.mail],
    ["Browser sessions (last 15 min)", d.browser_sessions], ["Web front end up", `${up} hours`], ["Version", d.version]].map(([a, b]) => h("div", { class: "row" }, h("div", { class: "grow", text: a }), h("div", { text: String(b), style: { fontWeight: 900 } })))));
}
async function about() {
  const body = frame("ABOUT THIS SERVICE", { jump: "ABOUT" });
  const c = state.cfg;
  body.append(h("div", { class: "panel" }, h("div", { class: "h1", text: c.service_name }), h("div", { class: "text", text:
    `${c.description}\n\nThis is an independent, non-commercial recreation inspired by the graphical online services of 1988-1992. It is not affiliated with or endorsed by Prodigy Services Company, IBM, Sears or any successor. All artwork, advertisements and products are original and fictional.\n\nThe same service is available three ways, with one member ID:\n  - this graphical browser screen\n  - SSH (encrypted)${c.ssh_port ? ` on port ${c.ssh_port}` : ""}\n  - Telnet (not encrypted)${c.telnet_port ? ` on port ${c.telnet_port}` : ""}\n\nVersion ${c.version}. Open source under the MIT License.` })));
}
const HELP = {
  default: "Use the numbers or click to choose. The command bar works on every page:\n NEXT - the next page of a list (or the next PATH stop)\n BACK - the previous page (also ESC)\n MENU - the service directory\n JUMP - go straight to an area by word, e.g. WEATHER\n HELP - this help\n PATH - step through your favorite areas\n LOOK - learn more about the advertisement\n EXIT - sign off\n\nThe Home key returns to Today's Highlights.",
};
async function help(topic) {
  const body = frame("HELP", { jump: "HELP" });
  const t2 = decodeURIComponent(topic || "");
  body.append(h("div", { class: "row" }, sectionIcon("help", 3), h("div", { class: "grow" }, h("div", { class: "h1", text: t2 ? `HELP: ${t2}` : "HELP" }),
    h("div", { class: "panel" }, h("div", { class: "text", text: HELP.default })),
    h("div", { class: "small", text: "Keyboard: the first letter of each command, digits for menu items, arrows to move, Enter to choose.", style: { marginTop: "6px" } }))));
}
async function sysop() {
  const body = frame("SYSOP FUNCTIONS", { jump: "SYSOP", prompt: "M members  A announcement  H provider health  L audit log" });
  if (state.me?.role !== "sysop" || !isMember()) { body.append(h("div", { class: "warn", text: "Not permitted." })); return; }
  const out = h("div", { class: "scroll", style: { height: "230px", marginTop: "6px" } });
  const showMembers = async (q = "") => {
    const d = await api(`/api/admin/members?q=${encodeURIComponent(q)}`);
    const tb = h("tbody");
    d.members.slice(0, 60).forEach((m) => tb.append(h("tr", { style: { cursor: "pointer" }, onclick: () => memberActions(m) }, h("td", { text: m.member_id }), h("td", { text: m.display_name }), h("td", { text: m.role }),
      h("td", { class: m.status === "active" ? "" : "warn", text: m.status + (m.locked ? " (locked)" : "") }), h("td", { class: "dim", text: when(m.last_login) }))));
    out.replaceChildren(h("table", { class: "grid" }, tb));
  };
  const memberActions = async (m) => {
    const choice = await dialog(`MEMBER ${m.member_id}`, h("div", { text: `${m.display_name} - ${m.role} - ${m.status}` }),
      [["Reset password", "reset"], [m.status === "active" ? "Suspend" : "Reactivate", m.status === "active" ? "suspend" : "reactivate"], ["Unlock", "unlock"], ["Role...", "role"], ["Close", null]]);
    if (!choice) return;
    const data = { action: choice };
    if (choice === "role") { const r = await dialog("ROLE", h("div", { text: "Choose a role:" }), [["member", "member"], ["moderator", "moderator"], ["sysop", "sysop"], ["Cancel", null]]); if (!r) return; data.role = r; }
    const r = await guard(() => api(`/api/admin/members/${m.member_id}`, data)); if (!r) return;
    if (r.temporary_password) await alertBox("TEMPORARY PASSWORD", `Give this one-time password to ${m.member_id}:\n\n${r.temporary_password}\n\nThey must change it at sign-on.`);
    showMembers();
  };
  body.append(h("div", { class: "row" }, sectionIcon("sysop", 2), h("div", { class: "h1", text: "SYSOP FUNCTIONS" })),
    h("div", { class: "row" }, h("button", { class: "btn", type: "button", text: "MEMBERS", onclick: () => current.keys.m() }), h("button", { class: "btn", type: "button", text: "ANNOUNCE", onclick: () => current.keys.a() }),
      h("button", { class: "btn", type: "button", text: "HEALTH", onclick: () => current.keys.h() }), h("button", { class: "btn", type: "button", text: "AUDIT LOG", onclick: () => current.keys.l() })),
    out, h("div", { class: "small dim", text: "More functions (boards, news sources, ads, sessions, refresh jobs) are in the terminal SYSOP area." }));
  current.keys.m = async () => { const q = await promptBox("MEMBERS", "Search by ID or name (blank = all):", ""); if (q !== null) showMembers(q); };
  current.keys.a = async () => { const ti = await promptBox("ANNOUNCEMENT", "Title:", "", { max: 80 }); if (!ti) return; const bd = await promptBox("ANNOUNCEMENT", "Text:", "", { max: 400 }); if (!bd) return;
    const r = await guard(() => api("/api/admin/announcements", { title: ti, body: bd, mode: "all" })); if (r) alertBox("ANNOUNCEMENT", "Published to every interface."); };
  current.keys.h = async () => { const d = await api("/api/admin/health"); const tb = h("tbody");
    d.providers.forEach((p) => tb.append(h("tr", {}, h("td", { text: p.name }), h("td", { text: `ok ${ago(p.last_ok)}` }), h("td", { class: p.failures ? "warn" : "ok", text: p.failures ? `${p.failures} failures: ${p.error}` : "healthy" }))));
    d.feeds.forEach((f) => tb.append(h("tr", {}, h("td", { text: `feed: ${f.name}` }), h("td", { text: `ok ${ago(f.last_ok)}` }), h("td", { class: f.failures ? "warn" : "ok", text: f.enabled ? (f.failures ? f.error : "healthy") : "off" }))));
    out.replaceChildren(h("table", { class: "grid" }, tb)); };
  current.keys.l = async () => { const d = await api("/api/admin/audit"); const tb = h("tbody");
    d.entries.forEach((a) => tb.append(h("tr", {}, h("td", { text: when(a.at) }), h("td", { text: a.actor }), h("td", { text: a.action }), h("td", { text: a.target }), h("td", { class: "dim", text: a.detail }))));
    out.replaceChildren(h("table", { class: "grid" }, tb)); };
  showMembers();
}

// ---------------------------------------------------------------------------------------------
// boot
async function boot() {
  fit();
  state.cfg = await api("/api/config").catch(() => ({ service_name: "PRODIGY CLASSIC REVIVAL", description: "" }));
  document.title = state.cfg.service_name;
  await refreshMe().catch(() => {});
  every(30000, () => state.me && refreshMe().catch(() => {}));
  const start = location.hash.replace(/^#\//, "");
  if (state.me) go(start && start !== "signon" ? start : "highlights", { replace: true });
  else go("signon", { replace: true });
}
// keep the mail poll alive across page changes (frame() clears per-page timers)
const _clear = clearTimers;
setInterval(() => state.me && refreshMe().catch(() => {}), 30000);
void _clear;
boot();
