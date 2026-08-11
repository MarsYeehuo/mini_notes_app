// Notes CRUD backed by the Anna storage Host API (anna.storage.get/set).
// Notes are deliberately NOT held in a browser-only store: every read and
// write round-trips through the host, which in the local harness is the
// legacy in-memory runtime_state and in production is APS KV.

import type { Anna } from "./anna";

export interface Note {
  id: string;
  text: string;
  createdAt: number;
}

export const NOTES_KEY = "mini-notes:notes";

export function makeId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  return `n-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
}

export async function loadNotes(anna: Anna): Promise<Note[]> {
  const res = await anna.storage.get({ key: NOTES_KEY });
  const raw = res?.value;
  if (typeof raw !== "string" || raw === "") return [];
  try {
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export async function saveNotes(anna: Anna, notes: Note[]): Promise<void> {
  await anna.storage.set({ key: NOTES_KEY, value: JSON.stringify(notes) });
}

export async function addNote(
  anna: Anna,
  notes: Note[],
  text: string,
): Promise<Note[]> {
  const note: Note = { id: makeId(), text: text.trim(), createdAt: Date.now() };
  const next = [...notes, note];
  await saveNotes(anna, next);
  return next;
}

export async function removeNote(
  anna: Anna,
  notes: Note[],
  id: string,
): Promise<Note[]> {
  const next = notes.filter((n) => n.id !== id);
  await saveNotes(anna, next);
  return next;
}
