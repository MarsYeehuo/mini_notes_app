// Mini Notes with LLM Summary - frontend entry.
//
// Data flow: this UI reads/writes notes through anna.storage (never a
// browser-only store) and asks for the LLM summary through
// anna.tools.invoke -> the notes-summarizer Executa -> sampling/createMessage.
// In `anna-app dev --no-llm` the summary call is expected to fail with
// [-32603], which this UI surfaces as-is.
//
// `anna` is always passed as an argument (never held in a module-scope
// binding) so the bundled output keeps the `anna.<ns>.<method>(` call sites
// visible to `anna-app validate --strict`'s host_api ACL grep.

import type { Anna } from "./anna";
import { connect } from "./anna";
import { loadNotes, addNote, removeNote, type Note } from "./storage";
import { summarizeNotes } from "./summarize";
import "./style.css";

const app = document.querySelector<HTMLDivElement>("#app")!;

app.innerHTML = `
  <main class="app">
    <header class="app-header">
      <h1>Mini Notes</h1>
      <p class="app-sub">Storage lives in the Anna host; summaries come from
      the local notes-summarizer Executa via sampling.</p>
      <p id="status" class="status" hidden></p>
    </header>

    <form id="note-form" class="note-form">
      <input id="note-input" type="text" placeholder="Write a note..."
             autocomplete="off" />
      <button type="submit">Add</button>
    </form>

    <button id="summarize-btn" class="summarize-btn" type="button">
      Summarize with LLM
    </button>
    <section id="summary" class="summary" hidden>
      <h2>Summary</h2>
      <p id="summary-out"></p>
      <p id="summary-meta" class="summary-meta"></p>
    </section>

    <section class="notes-section">
      <h2>Notes</h2>
      <p id="empty-hint" class="empty-hint">No notes yet.</p>
      <ul id="note-list" class="note-list"></ul>
    </section>
  </main>
`;

const noteInput = document.querySelector<HTMLInputElement>("#note-input")!;
const noteForm = document.querySelector<HTMLFormElement>("#note-form")!;
const noteList = document.querySelector<HTMLUListElement>("#note-list")!;
const emptyHint = document.querySelector<HTMLParagraphElement>("#empty-hint")!;
const summarizeBtn = document.querySelector<HTMLButtonElement>("#summarize-btn")!;
const summarySection = document.querySelector<HTMLElement>("#summary")!;
const summaryOut = document.querySelector<HTMLParagraphElement>("#summary-out")!;
const summaryMeta = document.querySelector<HTMLParagraphElement>("#summary-meta")!;
const statusEl = document.querySelector<HTMLParagraphElement>("#status")!;

let notes: Note[] = [];

function setStatus(text: string, kind: "ok" | "err" = "ok"): void {
  statusEl.textContent = text;
  statusEl.hidden = text === "";
  statusEl.classList.toggle("status-err", kind === "err");
}

function formatTime(ts: number): string {
  if (!ts) return "";
  const d = new Date(ts);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ` +
    `${p(d.getHours())}:${p(d.getMinutes())}`;
}

function render(anna: Anna): void {
  noteList.textContent = "";
  emptyHint.hidden = notes.length > 0;
  // The notes array mirrors anna.storage order (new notes are appended last),
  // so the rendered position IS the addition order (#1, #2, ...).
  notes.forEach((note, i) => {
    const li = document.createElement("li");
    li.className = "note";
    li.dataset.id = note.id;

    const idx = document.createElement("span");
    idx.className = "note-index";
    idx.textContent = `#${i + 1}`;
    idx.title = "添加顺序";

    const body = document.createElement("div");
    body.className = "note-body";

    const span = document.createElement("span");
    span.className = "note-text";
    span.textContent = note.text;

    const time = document.createElement("time");
    time.className = "note-time";
    time.textContent = formatTime(note.createdAt);
    time.title = "创建时间";

    body.append(span, time);

    const del = document.createElement("button");
    del.type = "button";
    del.className = "note-delete";
    del.textContent = "Delete";
    del.addEventListener("click", () => void onDelete(anna, note.id));

    li.append(idx, body, del);
    noteList.append(li);
  });
}

async function refresh(anna: Anna): Promise<void> {
  notes = await loadNotes(anna);
  render(anna);
}

async function onCreate(anna: Anna, e: SubmitEvent): Promise<void> {
  e.preventDefault();
  const text = noteInput.value.trim();
  if (!text) return;
  notes = await addNote(anna, notes, text);
  noteInput.value = "";
  render(anna);
  setStatus(`Saved "${text.slice(0, 24)}" via anna.storage.`);
}

async function onDelete(anna: Anna, id: string): Promise<void> {
  const gone = notes.find((n) => n.id === id);
  notes = await removeNote(anna, notes, id);
  render(anna);
  setStatus(gone ? `Deleted "${gone.text.slice(0, 24)}".` : "Deleted.");
}

async function onSummarize(anna: Anna): Promise<void> {
  if (notes.length === 0) {
    setStatus("Add a note before asking for a summary.", "err");
    return;
  }
  summarySection.hidden = true;
  summarizeBtn.disabled = true;
  setStatus("Requesting summary via anna.tools.invoke...");
  try {
    const res = await summarizeNotes(anna, notes.map((n) => n.text));
    summarizeBtn.disabled = false;
    if (res.summary) {
      summaryOut.textContent = res.summary;
      summaryMeta.textContent = [
        res.model && `model: ${res.model}`,
        res.stopReason && `stop: ${res.stopReason}`,
        res.note,
      ]
        .filter(Boolean)
        .join(" · ");
      summarySection.hidden = false;
      setStatus("Summary received from the notes-summarizer Executa.");
    } else {
      setStatus(res.note ?? "The Executa returned no summary.", "err");
    }
  } catch (err) {
    summarizeBtn.disabled = false;
    const message =
      err instanceof Error
        ? err.message
        : (err as { message?: string })?.message ??
          (err as { error?: { message?: string } })?.error?.message ??
          "Unknown error";
    // In `dev --no-llm` this surfaces the harness's [-32603] sampling error,
    // which is the expected failure mode for the UI acceptance path.
    setStatus(`Summary failed: ${message}`, "err");
  }
}

function bindEvents(anna: Anna): void {
  noteForm.addEventListener("submit", (e) => void onCreate(anna, e));
  summarizeBtn.addEventListener("click", () => void onSummarize(anna));
}

connect()
  .then(async (anna) => {
    await anna.window.set_title({ title: "Mini Notes" });
    bindEvents(anna);
    await refresh(anna);
    setStatus("Connected to the Anna host. Notes load via anna.storage.");
  })
  .catch((err) => {
    setStatus(
      `Could not connect to the Anna host: ${err?.message ?? String(err)}`,
      "err",
    );
  });
