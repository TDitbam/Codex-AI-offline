"use strict";
// Phone page. Everything from the AI goes in through textContent, never as HTML.
const $ = id => document.getElementById(id);
let token = localStorage.token || "", rev = "", state = null, timer = 0, sending = false;

async function api(path, data) {
  const reply = await fetch(path, {
    method: data ? "POST" : "GET",
    headers: data ? { "Content-Type": "application/json", "X-Token": token } : { "X-Token": token },
    body: data && JSON.stringify(data), signal: AbortSignal.timeout(15000),
  });
  if (reply.status === 401) { showPairing(); throw new Error("not paired"); }
  return { ok: reply.ok, ...(await reply.json()) };
}

// ----- pairing -----
function showPairing() {
  clearTimeout(timer);
  token = rev = ""; state = null; delete localStorage.token;
  $("pair").hidden = false; $("app").hidden = true;
}
$("pair").onsubmit = async event => {
  event.preventDefault();
  $("pairError").textContent = "";
  try {
    const answer = await api("/api/pair", { code: $("code").value.trim() });
    $("code").value = "";
    if (!answer.token) {
      $("pairError").textContent = "รหัสไม่ถูก หรือแผง \"มือถือ\" ที่คอมปิดอยู่ ถ้าผิดหลายครั้งให้รอ 1 นาที แล้วใช้รหัสใหม่";
      return;
    }
    localStorage.token = token = answer.token;
    start();
  } catch { $("pairError").textContent = "ติดต่อคอมไม่ได้"; }
};

// ----- reading answers aloud, with the phone's own voice -----
let reading = localStorage.reading === "1", lastRead = null, unlocked = false;
const synth = window.speechSynthesis;

function speak(text) {
  if (!reading || !synth) return;
  // Short pieces: some phones stop in the middle of a long text.
  for (const line of text.split(/\n+/))
    for (const piece of line.match(/.{1,160}(?:\s|$)|.{1,160}/g) || []) {
      if (!/[\p{L}\p{N}]/u.test(piece)) continue;
      const words = new SpeechSynthesisUtterance(piece.replace(/[*_`#>|]/g, " "));
      const lang = /[\u0E00-\u0E7F]/.test(piece) ? "th" : "en";
      words.lang = lang === "th" ? "th-TH" : "en-US";
      const voices = synth.getVoices().filter(v => v.lang.toLowerCase().startsWith(lang));
      const voice = voices.find(v => v.localService) || voices[0];
      if (voice) words.voice = voice;
      synth.speak(words);
    }
}
function showVoice() {
  $("voice").setAttribute("aria-pressed", reading);
  $("voice").textContent = (reading ? "🔊" : "🔇") + " อ่านคำตอบ";
  const voices = synth ? synth.getVoices() : [];
  note(reading && !synth ? "เบราว์เซอร์นี้อ่านออกเสียงไม่ได้ ลองใช้ Chrome หรือ Safari"
     : reading && !unlocked ? "แตะหน้าจอหนึ่งครั้งเพื่อเปิดเสียง"
     : reading && voices.length && !voices.some(v => v.lang.toLowerCase().startsWith("th"))
       ? "มือถือนี้ยังไม่มีเสียงไทย เพิ่มได้ในการตั้งค่า > ข้อความเป็นเสียง (Text-to-speech)" : "");
}
function note(text) { $("note").textContent = text; $("note").hidden = !text; }
$("voice").onclick = () => {
  reading = !reading;
  localStorage.reading = reading ? "1" : "0";
  if (synth) synth.cancel();
  showVoice();
  speak("เปิดเสียงอ่านคำตอบแล้ว");
};
// Browsers allow sound only after a touch.
document.addEventListener("click", () => {
  if (unlocked) return;
  unlocked = true;
  if (reading && synth) synth.speak(new SpeechSynthesisUtterance(" "));
  showVoice();
}, true);
if (synth) synth.onvoiceschanged = showVoice;

function readNews(before) {
  const mark = state.session + ":" + state.answers;
  if (!before || before.session !== state.session) { lastRead = mark; return; }   // old chats are not read
  if (state.permission && (!before.permission || before.permission.id !== state.permission.id))
    speak(state.permission.kind === "edit" ? "เอไอขออนุญาตแก้ไฟล์" : state.permission.kind === "tool" ? "เอไอขออนุญาตใช้เครื่องมือ" : "เอไอขออนุญาตรันคำสั่ง");
  if (state.busy || mark === lastRead) return;
  lastRead = mark;
  const last = state.rows.at(-1);
  const answer = state.rows.slice(state.rows.findLastIndex(row => row.role === "user") + 1).findLast(row => row.role === "assistant");
  if (answer) speak(answer.segments.map(part => part.code ? "มีโค้ดบนหน้าจอ" : part.body).join("\n"));
  if (last && last.role === "notice") speak(last.text);
}

// ----- drawing -----
function make(tag, kind, text) {
  const item = document.createElement(tag);
  if (kind) item.className = kind;
  if (text !== undefined) item.textContent = text;
  return item;
}
function drawPicture(row) {
  const box = make("figure"), image = make("img");
  image.alt = row.text;
  box.append(image, make("figcaption", "", "กำลังโหลดรูป..."));
  // An <img> cannot send the token, so the page fetches the file itself.
  fetch("/api/picture?name=" + encodeURIComponent(row.picture), { headers: { "X-Token": token } })
    .then(reply => reply.ok ? reply.blob() : Promise.reject())
    .then(blob => { image.onload = () => URL.revokeObjectURL(image.src); image.src = URL.createObjectURL(blob); box.lastChild.textContent = ""; })
    .catch(() => { box.lastChild.textContent = "เปิดรูปไม่ได้"; });
  return box;
}
function drawRow(row) {
  if (row.role === "picture") return drawPicture(row);
  if (row.role === "user") return make("div", "user", row.text);
  if (row.role === "notice") return make("div", "notice", row.text);
  if (row.role === "tool") {
    const box = make("details", row.ok ? "" : "failed");
    box.append(make("summary", "", (row.ok ? "✓ " : "✕ ") + row.text), make("pre", "", row.detail));
    return box;
  }
  const box = make("div");
  for (const part of row.segments) box.append(part.code ? make("pre", "", part.body) : make("p", "words", part.body.replace(/\*\*(.+?)\*\*/g, "$1")));
  return box;
}
const drawn = [];   // JSON of each row on the page: only changed rows are drawn again
function drawRows() {
  const list = $("rows"), atEnd = list.scrollHeight - list.scrollTop - list.clientHeight < 80;
  state.rows.forEach((row, index) => {
    const json = JSON.stringify(row);
    if (drawn[index] === json) return;
    const item = drawRow(row);
    if (list.children[index]) {
      if (list.children[index].open) item.open = true;
      list.children[index].replaceWith(item);
    } else list.append(item);
    drawn[index] = json;
  });
  while (list.children.length > state.rows.length) list.lastChild.remove();
  drawn.length = state.rows.length;
  if (atEnd) list.scrollTop = list.scrollHeight;
}
function draw() {
  drawRows();
  const chats = [make("option", "", state.project ? state.project + " - แชทใหม่" : "ยังไม่ได้เลือกโปรเจกต์ที่คอม")];
  chats[0].value = "";
  for (const chat of state.chats) { const item = make("option", "", chat.title); item.value = chat.id; chats.push(item); }
  $("chats").replaceChildren(...chats);
  $("chats").value = state.chats.some(chat => chat.id === state.session) ? state.session : "";
  $("chats").disabled = $("new").disabled = state.busy || !state.project;

  const plan = state.plan;
  $("plan").hidden = !plan;
  if (plan) $("plan").replaceChildren(make("b", "", "แผนงาน " + Math.min(plan.current - 1, plan.steps.length) + "/" + plan.steps.length),
    ...plan.steps.map((step, i) => make("div", i + 1 < plan.current ? "done" : i + 1 === plan.current ? "now" : "",
      (i + 1 < plan.current ? "✓ " : i + 1 === plan.current ? "▸ " : "○ ") + step)));

  const ask = state.permission;
  $("ask").hidden = !ask;
  if (ask && $("ask").dataset.id !== String(ask.id)) {
    $("ask").dataset.id = ask.id;
    $("askTitle").textContent = "AI ขออนุญาต: " + ask.title;
    $("askTarget").textContent = ask.target;
    $("askDiff").replaceChildren(...ask.diff.map((line, i) =>
      make("div", i < 2 ? "" : line[0] === "+" ? "plus" : line[0] === "-" ? "minus" : "", line || " ")));
    $("allow").textContent = ask.kind === "command" ? "รันคำสั่ง" : "อนุญาต";
    $("ask").scrollTop = 0;
  }
  if (ask) {
    $("askNote").textContent = ask.kind === "edit" ? "" : ask.kind === "tool" ? "ข้อมูลนี้จะถูกส่งให้โปรแกรมอื่น อ่านก่อนอนุญาต" :
      (state.admin ? "คำสั่งนี้จะรันด้วยสิทธิ์ admin " : "") + "คำสั่งทำได้ทุกอย่างในคอม และย้อนกลับไม่ได้ อ่านก่อนอนุญาต";
    $("allow").disabled = $("deny").disabled = false;
  }
  drawSend();
  $("status").textContent = state.status || state.model;
}
function drawSend() {
  const busy = state && state.busy;
  $("go").textContent = busy ? "หยุด" : "ส่ง";
  $("go").className = busy ? "danger" : "primary";
  $("go").disabled = sending || !busy && (!state || !state.project || !$("text").value.trim());
}

// ----- talking to the PC -----
async function refresh() {
  clearTimeout(timer);
  const mine = token;
  try {
    const answer = await api("/api/state?rev=" + rev);
    if (mine !== token) return;
    if (answer.state) {
      const before = state;
      rev = answer.rev; state = answer.state;
      draw(); readNews(before);
    } else if (state) $("status").textContent = state.status || state.model;
  } catch {
    if (!token) return;
    $("status").textContent = "ติดต่อคอมไม่ได้ กำลังลองใหม่...";
  }
  clearTimeout(timer);
  if (!document.hidden) timer = setTimeout(refresh, 1000);
}
async function act(data) {
  let ok = false;
  try { ok = (await api("/api/do", data)).ok; } catch { /* refresh shows it */ }
  await refresh();
  return ok;
}
$("send").onsubmit = async event => {
  event.preventDefault();
  if (sending) return;
  if (state.busy) { act({ do: "stop" }); return; }
  const text = $("text").value.trim();
  if (!text) return;
  sending = true; drawSend();
  if (synth) synth.cancel();
  if (await act({ do: "send", text })) { $("text").value = ""; $("rows").scrollTop = $("rows").scrollHeight; }
  sending = false; drawSend();
};
$("text").oninput = drawSend;
$("new").onclick = () => act({ do: "new" });
$("chats").onchange = () => act($("chats").value ? { do: "open", id: $("chats").value } : { do: "new" });
for (const [id, allowed] of [["allow", true], ["deny", false]])
  $(id).onclick = () => {
    $("allow").disabled = $("deny").disabled = true;
    act({ do: "answer", id: Number($("ask").dataset.id), allowed });   // the id: only what is on this screen
  };
document.addEventListener("visibilitychange", () => { if (!document.hidden && token) refresh(); });

function start() { $("pair").hidden = true; $("app").hidden = false; showVoice(); refresh(); }
if (token) start(); else showPairing();
