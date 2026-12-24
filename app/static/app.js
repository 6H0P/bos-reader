const $ = id => document.getElementById(id);
const audio = $("audio"), sampler = $("sampler");
const CHARS_PER_SECOND = 17;
const PLAY = "M7 4v16l13-8z", PAUSE = "M6 4h4v16H6zM14 4h4v16h-4z";

let docs = [], collection = "";  // the library, and the collection being shown ("" for all)
let doc = null, chapter = -1, lines = [], cur = 0, playing = false;
let loaded = "";            // which clip the audio element holds
let turn = 0;               // bumped on every jump, so stale async work can tell
let listVersion = Date.now();  // changes with the pronunciation list, so old clips aren't reused
let ahead = null;           // AbortController for sentences being prepared
let checked = false;        // whether we know yet which those are
let passage = null;         // a highlighted part being read by itself: {parts: [{i, begin, end}], back: the place to return to}
let preparing = false, ready = new Set();  // sentences of this chapter with audio in this voice

async function api(path, options = {}) {
  let res;
  try {
    res = await fetch("/api" + path, { ...options, headers: { "X-Reader": "1", ...options.headers } });
  } catch (e) {
    if (e.name === "AbortError") throw e;
    throw new Error("Can't reach the reader. Check that it's still running.");
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : "Something went wrong. Try again.");
  }
  return res.json();
}
const send = (method, data) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });

let noticeTimer;
function notice(text) {
  $("notice").textContent = text;
  $("notice").hidden = false;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => $("notice").hidden = true, 6000);
}
const attempt = fn => async (...args) => { try { await fn(...args); } catch (e) { notice(e.message); } };

// ---------- library ----------
async function showLibrary() {
  whole = false;
  passage = null;
  stop();
  turn++;
  doc = null;
  document.title = "BOS Reader";
  $("reader").hidden = true;
  $("library").hidden = false;
  docs = await api("/docs");
  showShelf();
}

const collections = () => [...new Set(docs.map(d => d.collection).filter(Boolean))].sort(byName);
const byName = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" }).compare;
const plain = text => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

const TRASH = `<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M4 6.5h16M9 6.5V4.2h6v2.3M6 6.5l.9 13.3h10.2L18 6.5M10 10.5v5.5M14 10.5v5.5" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>`;

const PENCIL = `<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path d="M4 20l1.2-4.8L16.4 4a2 2 0 0 1 2.8 0l.8.8a2 2 0 0 1 0 2.8L8.8 18.8 4 20ZM14.2 6.2l3.6 3.6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;

/** Turns a title into a text box. Return or clicking away saves, and Escape puts it back. */
function editTitle(d, line) {
  const box = document.createElement("input");
  let over = false;
  box.value = d.title;
  box.maxLength = 300;
  box.autocomplete = "off";
  box.setAttribute("aria-label", "Title");
  const finish = attempt(async save => {
    if (over) return;
    over = true;
    const wanted = box.value.trim(), byKey = document.activeElement === box;
    try {
      if (save && wanted && wanted !== d.title) d.title = (await api(`/docs/${d.id}/title`, send("PUT", { title: wanted }))).title;
    } finally {
      if (!doc) showShelf();
      if (byKey) document.querySelector(`#shelf [data-id="${d.id}"] .edit`)?.focus();
    }
  });
  box.onkeydown = e => {
    if (e.isComposing) return;
    if (e.key === "Enter" || e.key === "Escape") { e.preventDefault(); finish(e.key === "Enter"); }
  };
  box.onblur = () => finish(true);
  line.replaceChildren(box);
  line.parentElement.classList.add("editing");
  box.focus();
  box.select();
}

function showShelf() {
  const names = collections();
  if (!names.includes(collection)) collection = "";  // its last document was moved or deleted
  $("collection").replaceChildren(new Option("All", ""), ...names.map(n => new Option(n, n)));
  $("collection").value = collection;
  $("shelf-head").hidden = !docs.length;
  const words = plain($("find").value).split(/\s+/).filter(Boolean);
  const found = docs.filter(d => (!collection || d.collection === collection) && words.every(w => plain(d.title).includes(w)));
  const down = localStorage.sort === "za";
  found.sort((a, b) => byName(a.title, b.title) * (down ? -1 : 1));
  $("sort").classList.toggle("up", !down);
  $("sort").title = down ? "Titles, Z to A" : "Titles, A to Z";
  $("sort").setAttribute("aria-label", `Sort: ${$("sort").title}. Reverse the order`);
  // If you've scrolled down, a list that shrinks while you type would move the search box. Hold its height until the search is cleared.
  $("shelf").style.minHeight = words.length ? Math.max($("shelf").offsetHeight, parseFloat($("shelf").style.minHeight) || 0) + "px" : "";
  $("shelf-note").textContent = docs.length && !found.length ? `No titles match your search${collection ? ` in ${collection}` : ""}.` : "";
  $("shelf").replaceChildren(...found.map(d => {
    const li = document.createElement("li"), open = document.createElement("button");
    const meta = document.createElement("span"), del = document.createElement("button");
    open.className = "open";
    open.textContent = open.title = d.title;
    meta.className = "meta";
    const pct = d.sentences > 1 ? Math.round(100 * d.position / (d.sentences - 1)) : 0;
    meta.textContent = [d.author, d.position ? `${pct}% read` : "Not started", length(d.chars)].filter(Boolean).join(", ");
    const book = document.createElement("div"), line = document.createElement("div"), edit = document.createElement("button");
    book.className = "book";
    line.className = "title-line";
    edit.className = "icon-button edit";
    edit.innerHTML = PENCIL;
    edit.title = "Edit title";
    edit.setAttribute("aria-label", `Edit title, ${d.title}`);
    edit.onclick = () => editTitle(d, line);
    line.append(open, edit);
    book.append(line, meta);
    open.onclick = () => location.hash = d.id;
    del.className = "icon-button delete";
    del.innerHTML = TRASH;
    del.title = "Delete";
    del.setAttribute("aria-label", `Delete ${d.title}`);
    del.onclick = attempt(async () => {
      if (!confirm(`Delete "${d.title}" from your library?`)) return;
      await api("/docs/" + d.id, { method: "DELETE" });
      await showLibrary();
    });
    const tag = document.createElement("button"), name = document.createElement("span");
    tag.className = "tag";
    name.textContent = d.collection || "Add to collection";
    tag.append($("collect-doc").firstElementChild.cloneNode(true), name);
    tag.title = d.collection ? `Collection: ${d.collection}` : "Add to collection";
    tag.setAttribute("aria-label", `${tag.title}, for ${d.title}`);
    tag.onclick = () => openCollect(d);
    li.dataset.id = d.id;
    li.append(book, tag, del);
    return li;
  }));
}

$("collection").onchange = () => { collection = $("collection").value; showShelf(); };
$("find").oninput = showShelf;
$("sort").onclick = () => { localStorage.sort = localStorage.sort === "za" ? "az" : "za"; showShelf(); };
function showEverything() {  // so that something just added is there on the way back
  collection = "";
  $("find").value = "";
}

let collecting = null;      // the document whose collection is being chosen
function openCollect(d) {
  collecting = d;
  $("collect-name").value = "";
  const names = collections(), choose = new Option("Choose a collection", "");
  choose.disabled = choose.hidden = true;
  $("collect-list").replaceChildren(...d.collection ? [] : [choose], ...names.map(n => new Option(n, n)));
  $("collect-list").value = d.collection;
  $("collect-list").hidden = !names.length;
  $("collect-remove").hidden = !d.collection;
  $("collect").showModal();
}
const collect = attempt(async name => {
  const d = collecting;
  d.collection = (await api(`/docs/${d.id}/collection`, send("PUT", { name }))).collection;
  const listed = docs.find(x => x.id === d.id);
  if (listed) listed.collection = d.collection;
  $("collect").close();
  if (doc) notice(d.collection ? `Added to ${d.collection}.` : "Not in a collection now.");
  else showShelf();
});
$("collect-form").onsubmit = e => {
  e.preventDefault();
  if ($("collect-name").value.trim()) collect($("collect-name").value);
};
$("collect-list").onchange = () => collect($("collect-list").value);
$("collect-remove").onclick = () => collect("");
$("collect-close").onclick = () => $("collect").close();
$("collect-doc").onclick = attempt(async () => {
  const d = doc;
  docs = await api("/docs");
  if (doc === d) openCollect(d);
});

function length(chars) {
  const min = Math.max(1, Math.round(chars / CHARS_PER_SECOND / 60));
  return min < 60 ? `${min} min` : `${Math.floor(min / 60)} h ${min % 60} min`;
}

function showPaste(open) {
  $("add-toggle").setAttribute("aria-expanded", open);
  $("add-box").classList.toggle("closed", !open);
}
showPaste(localStorage.paste !== "closed");
$("add-toggle").onclick = () => {
  localStorage.paste = $("add-box").classList.contains("closed") ? "open" : "closed";
  showPaste(localStorage.paste === "open");
};

$("add").onsubmit = attempt(async e => {
  e.preventDefault();
  if (!$("text").value.trim()) return notice("Paste some text first.");
  const { id } = await api("/docs/text", send("POST", { title: $("title").value, text: $("text").value }));
  $("add").reset();
  showEverything();
  location.hash = id;
});

const addFile = attempt(async file => {
  if (!file) return;
  const form = new FormData();
  form.append("file", file);
  $("pick").disabled = true;
  $("pick").textContent = "Importing…";
  try {
    const { id } = await api("/docs/file", { method: "POST", body: form });
    showEverything();
    location.hash = id;
  } finally {
    $("pick").disabled = false;
    $("pick").textContent = "Import";
    $("file").value = "";
  }
});
$("pick").onclick = () => $("file").click();
$("file").onchange = () => addFile($("file").files[0]);
addEventListener("dragover", e => { e.preventDefault(); if (!doc) $("library").classList.add("dropping"); });
addEventListener("dragleave", e => { if (!e.relatedTarget) $("library").classList.remove("dropping"); });
addEventListener("drop", e => {
  e.preventDefault();
  $("library").classList.remove("dropping");
  if (!doc) addFile(e.dataTransfer.files[0]);
});

// ---------- reading ----------
async function openDoc(id) {
  whole = false;
  passage = null;
  stop();
  const t = ++turn, found = await api("/docs/" + id);
  if (t !== turn) return;
  doc = found;
  chapter = -1;
  loaded = "";
  document.title = doc.title;
  $("doc-title").textContent = doc.title;
  $("chapters").replaceChildren(...doc.chapters.map(c => new Option(c.title, c.idx)));
  $("chapters").hidden = doc.chapters.length < 2;
  $("library").hidden = true;
  $("reader").hidden = false;
  await goTo(doc.position, false);
}

const chapterOf = i => doc.chapters.findLast(c => c.first <= i && c.count).idx;

const nextChapter = () => doc.chapters.find(c => c.idx > chapter && c.count);

const TAGS = { title: "h2", heading: "h3", quote: "blockquote" };  // anything else is a plain paragraph

/** Puts a sentence in the paragraph `p`, with its italics and line breaks. */
function addSentence(p, s) {
  const span = document.createElement("span"), chars = [...s.text];  // whole characters, as the server counts them
  let at = 0;
  const textTo = end => { const text = chars.slice(at, end).join(""); at = end; return text; };
  for (const [start, end, kind] of s.marks) {
    span.append(textTo(start));
    if (kind === "i") {
      const slanted = document.createElement("i");
      slanted.append(textTo(end));
      span.append(slanted);
    } else {
      // A break before the first word goes outside the sentence, so the highlight starts on the new line.
      for (let n = kind === "gap" ? 2 : 1; n; n--) (start ? span : p).append(document.createElement("br"));
    }
  }
  span.append(textTo(chars.length));
  span.dataset.i = s.idx;
  p.append(span, " ");
}

async function showChapter(idx, t) {
  const rows = await api(`/docs/${doc.id}/chapters/${idx}`);
  if (t !== turn) return false;
  chapter = idx;
  lines = rows;
  const paras = [];
  let last = null, p;
  for (const s of rows) {
    if (s.para !== last) { paras.push(p = document.createElement(TAGS[s.style] || "p")); last = s.para; }
    addSentence(p, s);
  }
  $("page").replaceChildren(...paras);
  ready = new Set();
  checked = false;
  loadReady();
  $("chapters").value = idx;
  $("next-chapter").hidden = !nextChapter();
  cancelAnimationFrame(easing);
  scrollTo(0, 0);
  return true;
}

async function goTo(i, play, steer = true) {
  if (!doc || i < 0 || i >= doc.sentences) return;
  const t = ++turn;
  ahead?.abort();
  audio.pause();
  cur = i;
  setPlaying(play);
  const wanted = chapterOf(i);
  if (wanted !== chapter) {
    if (!await showChapter(wanted, t)) return;
    steer = true;  // the old place is gone with the old chapter
  }
  highlight();
  // Reading on by itself never pulls you back if you've scrolled away.
  if (steer || following && Math.abs(scrollY - at) <= 2) follow();
  else follow(false);
  if (!play && whole) prepareAhead(t);
  if (!passage) api(`/docs/${doc.id}/position`, send("PUT", { position: i })).catch(e => notice(e.message));
  if (play) startClip(t);
}

function clipUrl(i) {
  const part = passage?.parts.find(p => p.i === i), only = part ? `&begin=${part.begin}&end=${part.end}` : "";
  return `/api/docs/${doc.id}/audio/${i}?voice=${encodeURIComponent($("voice").value)}${only}&list=${listVersion}`;
}

function startClip(t = turn) {
  const url = clipUrl(cur);
  if (loaded !== url) {
    audio.src = loaded = url;
    $("play").classList.add("waiting");
  }
  audio.playbackRate = audio.defaultPlaybackRate = +$("speed").value;
  audio.play().catch(e => {
    if (t !== turn || e.name === "AbortError") return;
    setPlaying(false);
    if (e.name === "NotAllowedError") notice("The sound was blocked. Press play again.");
  });
  prepareAhead(t);
  showReady();
}

// Prepares the rest of the chapter, then any earlier part, so playback doesn't have to wait.
// `whole` keeps going after a pause; otherwise it runs only while playing.
let whole = false;
async function prepareAhead(t = turn) {
  ahead?.abort();
  const mine = ahead = new AbortController();
  if (passage) {
    for (const p of passage.parts.filter(p => p.i > cur)) {
      if (t !== turn || mine.signal.aborted || !passage) return;
      if (!(await fetch(clipUrl(p.i) + "&prepare=true", { signal: mine.signal }).catch(() => null))?.ok) return;  // playing will say what's wrong
    }
    return;
  }
  const start = playing ? cur + 1 : cur;
  preparing = true;
  showReady();
  try {
    await loadReady(mine.signal);
    const later = lines.filter(s => s.idx >= start), earlier = whole ? lines.filter(s => s.idx < start) : [];
    for (const s of [...later, ...earlier]) {
      if (t !== turn || mine.signal.aborted) return;
      if (ready.has(s.idx)) continue;
      const res = await fetch(clipUrl(s.idx) + "&prepare=true", { signal: mine.signal });
      if (!res.ok) throw new Error("Couldn't prepare the rest of this chapter. Play it, or press Prepare to try again.");
      ready.add(s.idx);
      showReady();
    }
    // Have the start of the next chapter waiting too.
    const next = lines.at(-1).idx + 1;
    for (let i = next; i < next + 3 && i < doc.sentences && t === turn; i++)
      await fetch(clipUrl(i) + "&prepare=true", { signal: mine.signal });
  } catch (e) {
    if (e.name !== "AbortError") { whole = false; notice(e.message.startsWith("Couldn't") ? e.message : "Can't reach the reader. Check that it's still running."); }
  } finally {
    if (ahead === mine) { ahead = null; preparing = false; if (allReady()) whole = false; showReady(); }
  }
}

async function loadReady(signal) {
  if (!$("voice").value) return;
  const id = doc.id, c = chapter, v = $("voice").value;
  const found = await api(`/docs/${id}/chapters/${c}/ready?voice=${encodeURIComponent(v)}`, { signal }).catch(e => {
    if (e.name === "AbortError") throw e;
    return [];
  });
  if (doc?.id !== id || chapter !== c || $("voice").value !== v) return;
  ready = new Set(found);
  checked = true;
  showReady();
}

const allReady = () => lines.length > 0 && lines.every(s => ready.has(s.idx));
function showReady() {
  if (!doc || !lines.length) return;
  const n = lines.filter(s => ready.has(s.idx)).length, all = n === lines.length;
  $("prep").hidden = all || !checked && !preparing;  // nothing to say once the whole chapter is ready
  $("prep-bar").max = lines.length;
  $("prep-bar").value = n;
  const waiting = $("play").classList.contains("waiting") && !ready.has(cur);
  $("prep-text").textContent = waiting ? "Creating this sentence…"
    : preparing ? `Preparing chapter: ${n} of ${lines.length} sentences`
    : `${n} of ${lines.length} sentences prepared`;
  $("prepare").textContent = whole ? "Stop preparing" : "Prepare whole chapter";
  showFold();
  if (!exporting) return;
  $("prep").hidden = false;
  $("prep-bar").max = exporting.total;
  $("prep-bar").value = exporting.done;
  const here = exporting.part ? "selection" : exporting.doc === doc.id && exporting.chapter === chapter ? "chapter" : "another chapter";
  $("prep-text").textContent = exporting.done < exporting.total
    ? `Exporting ${here}: ${exporting.done} of ${exporting.total} sentences` : `Exporting ${here}: making the file…`;
  $("prepare").textContent = "Cancel export";
}

/** The strip with the Prepare button can be folded away. An export always shows it, so you can follow or cancel it. */
function showFold() {
  const folded = !!localStorage.folded && !exporting;
  $("prep").classList.toggle("folded", folded);
  $("fold").hidden = !!exporting;
  $("fold").setAttribute("aria-expanded", !folded);
  $("fold").title = folded ? "Show chapter preparation" : "Hide";
  $("fold").setAttribute("aria-label", folded ? "Show chapter preparation" : "Hide chapter preparation");
}
$("fold").onclick = () => {
  if (localStorage.folded) delete localStorage.folded;
  else localStorage.folded = "yes";
  showFold();
};

// ---------- exporting ----------
let exporting = null;  // the server's report on what's being made into a file
async function watchExport() {
  let misses = 0;
  while (exporting) {
    await new Promise(r => setTimeout(r, 700));
    const now = await api("/export").catch(() => null);
    if (!exporting) return;
    if (!now && ++misses < 5) continue;
    if (now?.state === "working") { misses = 0; exporting = now; showReady(); continue; }
    const what = exporting.part ? "selection" : "chapter";
    exporting = null;
    if (now?.state === "done") {
      const link = document.createElement("a");
      link.href = `/api/export/${now.id}`;
      link.download = now.name;
      link.click();
    } else if (now?.state !== "idle") notice(`Couldn't export the ${what}. Try again.`);
    if (doc) { showReady(); loadReady(); }
  }
}
$("export").onclick = () => startExport();
/** Exports the chapter, or only the `parts` of it that are given. */
const startExport = attempt(async parts => {
  if (voiceless()) return;
  if (exporting) return notice("Something else is still being exported.");
  const only = parts ? `&first=${parts[0].i}&begin=${parts[0].begin}&last=${parts.at(-1).i}&end=${parts.at(-1).end}` : "";
  exporting = await api(`/docs/${doc.id}/chapters/${chapter}/export?voice=${encodeURIComponent($("voice").value)}${only}`, { method: "POST" });
  showOptions(false);
  showReady();
  watchExport();
});
async function cancelExport() {
  exporting = null;
  await api("/export", { method: "DELETE" });
  showReady();
  if (doc) loadReady();
}
// Pick up where we were if the page was reloaded.
api("/export").then(now => { if (now.state === "working") { exporting = now; showReady(); watchExport(); } }, () => {});

$("prepare").onclick = () => {
  if (exporting) return attempt(cancelExport)();
  if (voiceless()) return;
  whole = !whole;
  if (whole || playing) prepareAhead();
  else { ahead?.abort(); }
  showReady();
};

function highlight() {
  document.querySelector(".now")?.classList.remove("now");
  document.querySelector(`#page span[data-i="${cur}"]`)?.classList.add("now");
  showProgress();
}

// ---------- scrolling along ----------
// The page holds still while a sentence is read, then eases to the next one. If you scroll yourself,
// it leaves you where you are until you jump, press play, or ask to go back.
const calm = matchMedia("(prefers-reduced-motion: reduce)");
let following = false, easing = 0, at = 0;

function follow(on = true) {
  following = on;
  $("follow").hidden = on || !doc;
  cancelAnimationFrame(easing);
  easing = 0;
  if (on) easeTo(wantedScroll());
}

/** Where the page should rest for the current sentence: three lines above it, clear of the fade, and the rest of the view for what's next. */
function wantedScroll() {
  const span = document.querySelector(".now");
  if (!span) return scrollY;
  const threeLines = Math.max(84, 3 * parseFloat(getComputedStyle(span).lineHeight));  // small text also needs to clear the fade
  const furthest = document.documentElement.scrollHeight - innerHeight;
  return Math.min(furthest, Math.max(0, scrollY + span.getBoundingClientRect().top - document.querySelector("header").offsetHeight - threeLines));
}

function easeTo(wanted) {
  at = scrollY;
  let from = at, start = 0;
  const gap = wanted - from;
  if (Math.abs(gap) < 2) return;
  if (calm.matches) {
    // No motion: stay put until the sentence nears the edge, then move once.
    if (Math.abs(gap) > innerHeight * 0.25) { scrollTo(0, wanted); at = scrollY; }
    return;
  }
  // Far away: skip most of the distance and ease the rest.
  if (Math.abs(gap) > innerHeight * 1.5) from = wanted - Math.sign(gap) * innerHeight * 0.4;
  const time = Math.min(1100, 650 + Math.abs(wanted - from));
  easing = requestAnimationFrame(function step(now) {
    easing = 0;
    if (!doc) return;
    if (start && Math.abs(scrollY - at) > 2) return follow(false);  // the scroll bar was dragged
    start ||= now;
    const t = Math.min(1, (now - start) / time);
    scrollTo(0, from + (wanted - from) * (1 - Math.cos(Math.PI * t)) / 2);
    at = scrollY;
    if (t < 1) easing = requestAnimationFrame(step);
  });
}
addEventListener("resize", () => { if (doc && following) follow(); });
$("follow").onclick = () => follow();
// Let go at the first sign of scrolling by hand, or the glide would cancel it before it got going.
function letGo() {
  if (doc && following && !document.querySelector("dialog[open]")) follow(false);
}
addEventListener("wheel", e => { if (e.deltaY && !e.ctrlKey) letGo(); }, { passive: true });
addEventListener("touchmove", letGo, { passive: true });
addEventListener("keydown", e => {
  if (["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End"].includes(e.key) && !e.target.closest("input, select, textarea")) letGo();
});

// ---------- on to the next chapter ----------
// Scrolling on past the end opens the next chapter. It takes a fresh push once you're at the bottom, so the glide after
// a fast flick doesn't skip a chapter. While a voice is reading, only the button moves on, so scrolling can't cut it off.
const PAUSE_BETWEEN_PUSHES = 150;  // ms without a wheel event; a glide sends them far closer together
let lastWheel = 0, pushing = false;

const atEnd = () => scrollY + innerHeight >= document.documentElement.scrollHeight - 2;
const canScrollOn = () => doc && !playing && atEnd() && nextChapter() && !document.querySelector("dialog[open], :popover-open");
const goOn = () => jump(nextChapter().first, playing);
$("next-chapter").onclick = goOn;

addEventListener("wheel", e => {
  if (e.ctrlKey || !e.deltaY) return;
  const fresh = e.timeStamp - lastWheel > PAUSE_BETWEEN_PUSHES;
  lastWheel = e.timeStamp;
  if (fresh) pushing = e.deltaY > 0 && !!canScrollOn();
  if (!pushing || e.deltaY < 0) return;
  pushing = false;
  holdStill();
  goOn();
}, { passive: true });

/** Ignores the rest of the push that opened the chapter, so it starts at the top. */
function holdStill() {
  let last = performance.now();
  const swallow = e => {
    if (e.timeStamp - last > PAUSE_BETWEEN_PUSHES) return removeEventListener("wheel", swallow, true);
    last = e.timeStamp;
    lastWheel = e.timeStamp;
    e.preventDefault();
    e.stopImmediatePropagation();
  };
  addEventListener("wheel", swallow, { capture: true, passive: false });
}
addEventListener("keydown", e => {
  if (!["ArrowDown", "PageDown", "End"].includes(e.key) || e.repeat || e.metaKey || e.altKey || e.ctrlKey) return;
  if (e.target.closest("input, select, textarea") || !canScrollOn()) return;
  e.preventDefault();
  goOn();
});

function showProgress() {
  if (!doc) return;
  let done = doc.chapters[chapter].chars_before;
  for (const s of lines) if (s.idx < cur) done += s.text.length;
  $("fill").style.width = 100 * done / doc.chars + "%";
  $("left").textContent = length((doc.chars - done) / +$("speed").value) + " left";
}

function setPlaying(on) {
  playing = on;
  $("play-icon").setAttribute("d", on ? PAUSE : PLAY);
  $("play").setAttribute("aria-label", on ? "Pause" : "Play");
  if (!on) $("play").classList.remove("waiting");
  if ("mediaSession" in navigator) {
    navigator.mediaSession.playbackState = on ? "playing" : "paused";
    if (doc) navigator.mediaSession.metadata = new MediaMetadata({ title: doc.title, artist: doc.author });
  }
}

function stop() { audio.pause(); if (!whole) ahead?.abort(); setPlaying(false); showReady(); }
function toggle() {
  if (!doc) return;
  if (playing) return stop();
  if (voiceless()) return;
  sampler.pause();
  setPlaying(true);
  follow();
  startClip();
}

audio.onplaying = () => { $("play").classList.remove("waiting"); if (!passage) ready.add(cur); showReady(); };
audio.onended = attempt(async () => {
  if (!playing) return;
  loaded = "";
  if (passage && !passage.parts.some(p => p.i > cur)) {
    // Done: stop, and keep the place you were reading before.
    cur = passage.back;
    passage = null;
    setPlaying(false);
    highlight();
    follow(false);
    loadReady();
    return;
  }
  if (cur + 1 < doc.sentences) await goTo(cur + 1, true, false);
  else setPlaying(false);
});
audio.onerror = () => {
  if (!loaded) return;
  loaded = "";
  stop();
  notice("Couldn't create the speech for this sentence. Press play to try again.");
};

const jump = attempt((i, play) => { passage = null; return goTo(i, play); });
$("play").onclick = toggle;
$("prev").onclick = () => jump(cur - 1, playing);
$("next").onclick = () => jump(cur + 1, playing);
$("back").onclick = () => location.hash = "";
$("page").onclick = e => {
  const span = e.target.closest("[data-i]");
  if (span && !closing && !String(getSelection())) jump(+span.dataset.i, true);
};
$("chapters").onchange = () => jump(doc.chapters[+$("chapters").value].first, playing);
addEventListener("keydown", e => {
  if (!doc || $("names").open || $("prefs").open || $("collect").open || e.metaKey || e.ctrlKey || e.altKey || e.target.closest("button, select, input, textarea")) return;
  if (e.key === " ") { e.preventDefault(); toggle(); }
  if (e.key === "ArrowLeft") jump(cur - 1, playing);
  if (e.key === "ArrowRight") jump(cur + 1, playing);
});
if ("mediaSession" in navigator) {
  const on = (name, fn) => navigator.mediaSession.setActionHandler(name, fn);
  on("play", () => playing || toggle());
  on("pause", () => playing && stop());
  on("previoustrack", () => jump(cur - 1, playing));
  on("nexttrack", () => jump(cur + 1, playing));
}

// ---------- right-click menu ----------
const WORD = /[\p{L}\p{N}\p{M}'’-]/u;

/** The highlighted text as parts of sentences, stretched to whole words. Characters are counted the way the server does. */
function partsOf(range) {
  const parts = [];
  for (const span of $("page").querySelectorAll("[data-i]")) {
    if (!range.intersectsNode(span)) continue;
    const chars = [...span.textContent], before = (node, offset) => {
      const r = document.createRange();
      r.selectNodeContents(span);
      r.setEnd(node, offset);
      return [...r.toString()].length;
    };
    let begin = span.contains(range.startContainer) ? before(range.startContainer, range.startOffset) : 0;
    let end = span.contains(range.endContainer) ? before(range.endContainer, range.endOffset) : chars.length;
    while (begin < end && !WORD.test(chars[begin])) begin++;
    while (end > begin && !WORD.test(chars[end - 1])) end--;
    if (begin >= end) continue;
    while (begin && WORD.test(chars[begin - 1])) begin--;
    while (end < chars.length && WORD.test(chars[end])) end++;
    // Take the punctuation around it too: all that's left at either end, or else what's right after the last word.
    if (!chars.slice(0, begin).some(c => WORD.test(c))) begin = 0;
    while (end < chars.length && !WORD.test(chars[end]) && chars[end].trim()) end++;
    if (!chars.slice(end).some(c => WORD.test(c))) end = chars.length;
    parts.push({ i: +span.dataset.i, begin, end });
  }
  return parts;
}

function wordAt(x, y) {
  const at = document.caretRangeFromPoint(x, y), node = at?.startContainer;
  if (node?.nodeType !== Node.TEXT_NODE || !$("page").contains(node)) return "";
  const text = node.data;
  let begin = at.startOffset, end = begin;
  while (begin && WORD.test(text[begin - 1])) begin--;
  while (end < text.length && WORD.test(text[end])) end++;
  return text.slice(begin, end).replace(/^['’-]+|['’-]+$/g, "");
}

function readPassage(parts) {
  if (voiceless()) return;
  sampler.pause();
  const back = passage?.back ?? cur;
  passage = { parts, back };
  loaded = "";
  attempt(goTo)(parts[0].i, true, false);
}

// A right click selects the word under it before the menu is asked for, so look at what was highlighted first.
let highlighted = null;
$("page").addEventListener("mousedown", e => {
  if (e.button !== 2 && !e.ctrlKey) return;
  const s = getSelection(), range = s.rangeCount && !s.isCollapsed ? s.getRangeAt(0).cloneRange() : null;
  const under = r => e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
  highlighted = range && [...range.getClientRects()].some(under) ? range : null;
}, true);

$("page").addEventListener("contextmenu", e => {
  const span = e.target.closest("[data-i]"), range = highlighted;
  highlighted = null;
  const parts = range ? partsOf(range) : span ? [{ i: +span.dataset.i, begin: 0, end: [...span.textContent].length }] : [];
  if (!parts.length) return;
  e.preventDefault();
  const text = range ? String(range).replace(/\s+/g, " ").trim() : "", what = range ? "selection" : "sentence";
  const word = text && text.split(" ").length <= 4 && text.length <= 60 ? text.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, "") : wordAt(e.clientX, e.clientY);
  const items = [[`Read ${what}`, () => readPassage(parts)], [`Export ${what} as M4A`, () => startExport(parts)]];
  if (word) items.push([`Look up “${word}”`, () => lookUp(word, e.clientX, e.clientY)]);
  if (range) items.push(["Copy", () => navigator.clipboard.writeText(text)]);
  $("menu").replaceChildren(...items.map(([label, run]) => {
    const b = document.createElement("button");
    b.setAttribute("role", "menuitem");
    b.textContent = label;
    b.onclick = () => { $("menu").hidePopover(); attempt(run)(); };
    return b;
  }));
  showAt($("menu"), e.clientX, e.clientY);
  $("menu").firstChild.focus({ focusVisible: false });
  if (range) { getSelection().removeAllRanges(); getSelection().addRange(range); }  // moving the focus can clear it
});

/** Opens a panel at a point, or to the other side of it where there's no room. */
function showAt(panel, x, y) {
  panel.showPopover();
  const { width, height } = panel.getBoundingClientRect(), edge = 8;
  panel.style.left = Math.max(edge, x + width + edge > innerWidth ? x - width : x) + "px";
  panel.style.top = Math.max(edge, Math.min(y, innerHeight - height - edge)) + "px";
}
$("menu").addEventListener("keydown", e => {
  const move = { ArrowDown: 1, ArrowUp: -1 }[e.key], all = [...$("menu").children];
  if (move) { e.preventDefault(); all.at((all.indexOf(document.activeElement) + move) % all.length).focus(); }
});
$("menu").addEventListener("contextmenu", e => e.preventDefault());
// The menu closes itself, because in Safari's engine letting go of the right button would count as clicking away from it.
addEventListener("keydown", e => {
  if (!["Escape", "Tab"].includes(e.key) || !$("menu").matches(":popover-open")) return;
  e.preventDefault();
  $("menu").hidePopover();
});
addEventListener("blur", () => $("menu").matches(":popover-open") && $("menu").hidePopover());
// A click that closes the menu or the dictionary does only that. It doesn't start reading where it landed.
let closing = false;
addEventListener("pointerdown", e => {
  closing = ["menu", "define"].some(id => $(id).matches(":popover-open") && !$(id).contains(e.target));
  if (closing && $("menu").matches(":popover-open")) $("menu").hidePopover();
}, true);
for (const id of ["menu", "define"]) {
  addEventListener("resize", () => $(id).matches(":popover-open") && $(id).hidePopover());
  // Scrolling by hand closes them. The page moving along by itself doesn't.
  addEventListener("wheel", e => $(id).matches(":popover-open") && !$(id).contains(e.target) && $(id).hidePopover(), { passive: true });
}

async function lookUp(word, x, y) {
  const found = await api("/define?word=" + encodeURIComponent(word));
  $("define-word").textContent = found.word || word;
  $("define-said").textContent = found.said;
  $("define-body").replaceChildren(...found.lines.map(({ kind, text }) => {
    const line = document.createElement(kind === "section" ? "h3" : "p");
    line.className = kind;
    line.textContent = text;
    return line;
  }));
  showAt($("define"), x, y);
  $("define-body").scrollTop = 0;
}

// ---------- voice and speed ----------
function showOptions(open) {
  $("options-panel").hidden = !open;
  $("options").classList.toggle("open", open);
  $("options-open").setAttribute("aria-expanded", open);
}
$("options-open").onclick = () => showOptions($("options-panel").hidden);
addEventListener("pointerdown", e => { if (!e.target.closest("#options, #voices, dialog")) showOptions(false); });
addEventListener("keydown", e => {
  if (e.key !== "Escape" || $("options-panel").hidden || document.querySelector("dialog[open], :popover-open")) return;
  showOptions(false);
  $("options-open").focus();
});
$("voice").onchange = () => {
  localStorage.readerVoice = $("voice").value;
  sampler.pause();
  whole = false;
  ahead?.abort();
  ready = new Set();
  checked = false;
  if (playing) attempt(goTo)(cur, true);
  else { loaded = ""; loadReady(); }
};
$("speed").onchange = () => {
  localStorage.speed = $("speed").value;
  audio.playbackRate = audio.defaultPlaybackRate = +$("speed").value;
  showProgress();
};
$("voice-open").onclick = e => { if (voiceless()) e.preventDefault(); };
$("sample").onclick = () => {
  if (voiceless()) return;
  stop();
  sampler.src = `/api/voices/${encodeURIComponent($("voice").value)}/sample`;
  sampler.play().catch(e => { if (e.name !== "AbortError") notice("Couldn't play the sample. Try again."); });
};

// ---------- pronunciation ----------
function hear(word, say) {
  if (!$("voice").value) return $("names-note").textContent = "Download the voices first, then you can listen.";
  stop();
  const q = new URLSearchParams({ word, say, voice: $("voice").value });
  sampler.src = "/api/pronunciations/preview?" + q;
  sampler.play().catch(e => { if (e.name !== "AbortError") $("names-note").textContent = "Couldn't play that. Try again."; });
}
const inDialog = fn => async (...args) => { try { await fn(...args); } catch (e) { $("names-note").textContent = e.message; } };

let names = [];
const FEW_NAMES = 6;  // more than this and the list gets a search box and scrolls by itself, so the panel stays the same size
/** Loads the list again. `show` is a word to bring into view. */
async function listNames(show) {
  names = (await api("/pronunciations")).sort((a, b) => byName(a.word, b.word));
  if (show || names.length <= FEW_NAMES) $("names-find").value = "";
  showNames();
  if (!show) return;
  const row = [...$("name-list").children].find(li => li.dataset.word === show.toLowerCase());
  if (row) $("name-list").scrollTop = row.offsetTop - $("name-list").offsetTop - $("name-list").clientHeight / 3;
}
function showNames() {
  const many = names.length > FEW_NAMES, words = plain($("names-find").value).split(/\s+/).filter(Boolean);
  const found = names.filter(n => words.every(w => plain(`${n.word} ${n.say}`).includes(w)));
  $("names-find").hidden = !many;
  $("names-find").placeholder = `Search ${names.length} names`;
  $("name-list").classList.toggle("many", many);
  if (names.length && !found.length) {
    const none = document.createElement("li");
    none.textContent = "No names match your search.";
    return $("name-list").replaceChildren(none);
  }
  $("name-list").replaceChildren(...found.map(n => {
    const li = document.createElement("li"), text = document.createElement("div");
    text.textContent = `${n.word}: ${n.say}`;
    li.dataset.word = n.word.toLowerCase();
    const button = (label, fn) => {
      const b = document.createElement("button");
      b.textContent = label;
      b.setAttribute("aria-label", `${label} ${n.word}`);
      b.onclick = fn;
      return b;
    };
    li.append(text,
      button("Listen", () => hear(n.word, n.say)),
      button("Edit", () => { $("word").value = n.word; $("say").value = n.say; $("say").focus(); }),
      button("Remove", inDialog(async () => {
        await api("/pronunciations?word=" + encodeURIComponent(n.word), { method: "DELETE" });
        await namesChanged(`Removed ${n.word}.`);
      })));
    return li;
  }));
}
$("names-find").oninput = () => { showNames(); $("name-list").scrollTop = 0; };
async function namesChanged(note, word) {
  listVersion = Date.now();
  loaded = "";
  ready = new Set();
  checked = false;
  if (doc) loadReady();
  $("names-note").textContent = note;
  await listNames(word);
}
$("fix").onclick = inDialog(async () => {
  const picked = String(getSelection()).replace(/\s+/g, " ").trim();
  stop();
  $("name-form").reset();
  $("names-find").value = "";
  $("names-note").textContent = "";
  if (picked && picked.length <= 100) $("word").value = picked;
  $("names").showModal();
  (picked ? $("say") : $("word")).focus();
  $("name-list").scrollTop = 0;
  await listNames();
});
$("hear").onclick = () => {
  if (!$("word").value.trim()) return $("names-note").textContent = "Type a name first.";
  hear($("word").value, $("say").value);
};
$("name-form").onsubmit = inDialog(async e => {
  e.preventDefault();
  const word = $("word").value.trim();
  await api("/pronunciations", send("PUT", { word, say: $("say").value }));
  $("name-form").reset();
  await namesChanged(`Saved ${word}.`, word);
});
$("names-close").onclick = () => $("names").close();
$("names").onclose = () => sampler.pause();

// ---------- panels that can be moved ----------
for (const panel of [$("prefs"), $("names")]) {
  const title = panel.querySelector("h2");
  let grabbed = null, spot = null;  // spot is empty until the panel is first moved, so it starts in the center
  const place = () => {
    if (!spot || !panel.open) return;
    // Always fully inside the window.
    const x = Math.max(0, Math.min(spot.x, innerWidth - panel.offsetWidth));
    const y = Math.max(0, Math.min(spot.y, innerHeight - panel.offsetHeight));
    panel.style.margin = 0;
    panel.style.inset = `${y}px auto auto ${x}px`;
  };
  title.addEventListener("pointerdown", e => {
    if (e.button) return;
    const box = panel.getBoundingClientRect();
    grabbed = { x: e.clientX - box.left, y: e.clientY - box.top };
    title.setPointerCapture(e.pointerId);
    panel.classList.add("moving");
  });
  title.addEventListener("pointermove", e => {
    if (!grabbed) return;
    spot = { x: e.clientX - grabbed.x, y: e.clientY - grabbed.y };
    place();
  });
  title.addEventListener("lostpointercapture", () => { grabbed = null; panel.classList.remove("moving"); });
  new ResizeObserver(place).observe(panel);  // also when it opens
  addEventListener("resize", place);
}

// ---------- preferences ----------
function chooseBackground(color) {
  localStorage.background = color;
  setBackground(color);
  showBackgrounds();
  showMode();
}
function pickBackground(color) {
  delete localStorage.switchedTo;  // a fresh choice, so light and dark follow it from here
  chooseBackground(color);
}
function showMode() {
  const dark = isDark(savedBackground());
  for (const b of document.querySelectorAll(".mode")) {
    b.setAttribute("aria-checked", dark);
    b.title = dark ? "Switch to light mode" : "Switch to dark mode";
  }
}
for (const b of document.querySelectorAll(".mode")) b.onclick = () => chooseBackground(otherModeBackground());
showMode();
function showBackgrounds() {
  const chosen = savedBackground();
  for (const b of document.querySelectorAll(".backgrounds button")) b.setAttribute("aria-pressed", b.dataset.color === chosen);
  $("own").value = chosen;
  $("own-color").classList.toggle("chosen", !BACKGROUNDS.some(b => b[1] === chosen));
}
for (const [name, color] of BACKGROUNDS) {
  const b = document.createElement("button"), swatch = document.createElement("span");
  b.type = "button";
  b.dataset.color = color;
  swatch.className = "swatch";
  swatch.style.background = color;
  b.append(swatch, name);
  b.onclick = () => pickBackground(color);
  $(isDark(color) ? "dark-backgrounds" : "light-backgrounds").append(b);
}
$("own").oninput = () => pickBackground($("own").value);
// Not a system menu: those draw every name in the font that's chosen, instead of its own.
const fontColumns = document.createElement("div");
fontColumns.className = "voice-columns";
for (const style of ["Serif", "Sans-serif"]) {
  const column = document.createElement("div"), h = document.createElement("h3");
  column.setAttribute("role", "group");
  column.setAttribute("aria-label", h.textContent = style);
  column.append(h, ...FONTS.filter(f => f[3] === style).map(([name, family, , , weight]) => {
    const b = document.createElement("button");
    b.type = "button";
    b.dataset.font = b.textContent = name;
    b.style.fontFamily = family;
    b.style.fontWeight = weight;
    b.onclick = () => {
      $("fonts").hidePopover();
      localStorage.font = name;
      fontChanged();
    };
    return b;
  }));
  fontColumns.append(column);
}
$("fonts").append(fontColumns);
$("fonts").addEventListener("beforetoggle", e => {
  if (e.newState !== "open") return;
  // Above or below the button, wherever there's more room.
  const box = $("font-open").getBoundingClientRect(), above = box.top, below = innerHeight - box.bottom, up = above > below;
  Object.assign($("fonts").style, { left: box.left + "px", width: box.width + "px", maxHeight: Math.max(above, below) - 16 + "px",
    top: up ? "auto" : box.bottom + 6 + "px", bottom: up ? innerHeight - box.top + 6 + "px" : "auto" });
});
function showFont() {
  const [name, family, , , weight] = savedFont();
  $("font-open").textContent = name;
  for (const b of $("fonts").querySelectorAll("button")) b.setAttribute("aria-pressed", b.dataset.font === name);
  $("size").value = savedSize();
  $("size-value").textContent = savedSize() + " px";
  $("font-open").style.fontFamily = family;
  $("font-open").style.fontWeight = weight;
}
function fontChanged() {
  setFont(savedFont());
  showFont();
  if (doc && following) {  // the lines have moved, so stay with the current sentence
    follow(false);
    scrollTo(0, wantedScroll());
    follow();
  }
}
$("size").min = SMALLEST;
$("size").max = LARGEST;
$("size").oninput = () => {
  localStorage.textSize = $("size").value;
  fontChanged();
};
// They move again once a font from the fonts folder has been read.
document.fonts.addEventListener("loadingdone", () => { if (doc && following) follow(); });

function openPreferences() {
  if (document.querySelector("dialog[open]")) return;
  showBackgrounds();
  showFont();
  $("prefs").showModal();
}
for (const b of document.querySelectorAll(".prefs-open")) b.onclick = openPreferences;
$("prefs-close").onclick = () => $("prefs").close();
addEventListener("keydown", e => {
  if (e.key === "," && (e.metaKey || e.ctrlKey)) { e.preventDefault(); openPreferences(); }
});

// ---------- first-run voice download ----------
/** Says what to do when there's nothing to read with yet. */
function voiceless() {
  if ($("voice").value) return false;
  if (downloading) notice("The voices are still downloading. You can listen as soon as they're ready.");
  else {
    location.hash = "";
    notice("Download the voices first, then you can listen.");
  }
  return true;
}
let downloading = false;
const gb = n => (n / 1e9).toFixed(1);
let downloadTimer;
async function checkDownload() {
  clearTimeout(downloadTimer);
  showDownload(await api("/download"));
}
function showDownload(d) {
  const waiting = !$("get-voices").hidden;
  $("get-voices").hidden = d.state === "ready" || d.state === "unavailable";
  if (d.state === "ready" && waiting) {
    fillVoices().then(() => { if (doc) loadReady(); notice("The voices are ready."); }, e => notice(e.message));
  }
  if ($("get-voices").hidden) return;
  const working = downloading = d.state === "working", started = d.done > 0;
  $("get-voices-text").textContent = working ? `Downloading: ${gb(d.done)} of ${gb(d.total)} GB. You can add books while you wait.`
    : d.error ? d.error
    : started ? `Paused at ${gb(d.done)} of ${gb(d.total)} GB.`
    : `BOS Reader needs its voices before it can read aloud. It's a one-time download of ${gb(d.total)} GB from Hugging Face with 33 voices, American and British, and then everything works offline.`;
  $("get-voices-bar").hidden = !working && !started;
  $("get-voices-bar").max = d.total;
  $("get-voices-bar").value = d.done;
  $("get-voices-button").textContent = working ? "Pause" : started ? "Continue" : "Download voices";
  $("get-voices-button").onclick = attempt(async () => {
    showDownload(await api("/download/" + (working ? "pause" : "start"), { method: "POST" }));
  });
  if (working) downloadTimer = setTimeout(() => checkDownload().catch(() => { downloadTimer = setTimeout(checkDownload, 5000); }), 1000);
}

// The hidden select holds the choice; the panel is how you make it.
async function fillVoices() {
  const voices = await api("/voices");
  $("voice").replaceChildren(...voices.map(v => new Option(v.name, v.id)));
  for (const id of [localStorage.readerVoice, "q_george"]) {
    if (id) $("voice").value = id;
    if (id && $("voice").value === id) break;
  }
  if (!$("voice").value) $("voice").selectedIndex = 0;

  $("voices").replaceChildren(voiceColumns(voices));
  showVoice();
}

/** A column each for American men, American women, British men and British women, names in order. */
function voiceColumns(voices) {
  const grid = document.createElement("div"), columns = {};
  grid.className = "voice-columns";
  for (const v of voices) (columns[v.group] ||= []).push(v);
  for (const heading of Object.keys(columns).sort()) {
    const column = document.createElement("div"), h = document.createElement("h3");
    column.setAttribute("role", "group");
    column.setAttribute("aria-label", h.textContent = heading);
    column.append(h, ...columns[heading].sort((a, b) => a.name.localeCompare(b.name)).map(v => {
      const b = document.createElement("button");
      b.dataset.voice = v.id;
      b.textContent = v.name;
      b.onclick = () => {
        $("voices").hidePopover();
        if ($("voice").value === v.id) return;
        $("voice").value = v.id;
        $("voice").onchange();
        showVoice();
      };
      return b;
    }));
    grid.append(column);
  }
  return grid;
}

function showVoice() {
  $("voice-open").textContent = $("voice").selectedOptions[0]?.text ?? "None yet";
  for (const b of $("voices").querySelectorAll("[data-voice]")) b.setAttribute("aria-pressed", b.dataset.voice === $("voice").value);
}

$("voices").addEventListener("beforetoggle", e => {
  if (e.newState !== "open") return;
  $("voices").style.bottom = document.querySelector("footer").offsetHeight + 10 + "px";
  $("voices").style.maxHeight = innerHeight - document.querySelector("footer").offsetHeight - 24 + "px";
});
// Both menus of names work the same way.
for (const menu of [$("voices"), $("fonts")]) {
  menu.addEventListener("toggle", e => {
    if (e.newState === "open") menu.querySelector('[aria-pressed="true"]')?.focus();
  });
  addEventListener("resize", () => { if (menu.matches(":popover-open")) menu.hidePopover(); });
  menu.addEventListener("wheel", e => e.stopPropagation(), { passive: true });
  // Escape closes only the menu, not the panel behind it. Arrow keys move around the columns.
  menu.addEventListener("keydown", e => {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      return menu.hidePopover();
    }
    const move = { ArrowUp: [0, -1], ArrowDown: [0, 1], ArrowLeft: [-1, 0], ArrowRight: [1, 0] }[e.key];
    if (!move) return;
    e.preventDefault();
    e.stopPropagation();
    const column = e.target.closest(".voice-columns > div");
    if (!column) return;
    const row = [...column.querySelectorAll("button")].indexOf(e.target);
    const columns = [...column.parentNode.children];
    const names = columns[columns.indexOf(column) + move[0]]?.querySelectorAll("button");
    names?.[move[0] ? Math.min(row, names.length - 1) : row + move[1]]?.focus();
  });
}
$("prefs").querySelector(".body").addEventListener("scroll", () => $("fonts").hidePopover());

const route = attempt(async () => {
  const id = location.hash.slice(1);
  if (!id) return showLibrary();
  try { await openDoc(id); } catch (e) { location.hash = ""; throw e; }
});

attempt(async () => {
  for (const s of [0.75, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2, 2.5]) $("speed").add(new Option(s + "×", s));
  $("speed").value = localStorage.speed || "1";
  if (!$("speed").value) $("speed").value = "1";
  await fillVoices();
  await checkDownload();
  addEventListener("hashchange", route);
  await route();
})();
