// Summarize flow: anna.tools.invoke → bundled Executa → sampling/createMessage.
// The summary is NOT computed locally — it comes from the host LLM (or the
// local --mock-sampling bridge in `anna-app executa dev`).

import type { Anna, InvokeReply } from "./anna";
import { resolveToolId } from "./anna";

export interface SummaryResult {
  summary?: string;
  model?: string;
  usage?: unknown;
  stopReason?: string;
  note?: string;
}

export const SUMMARIZE_METHOD = "summarize";

export async function summarizeNotes(
  anna: Anna,
  texts: string[],
  maxWords = 80,
): Promise<SummaryResult> {
  const reply: InvokeReply = await anna.tools.invoke({
    tool_id: resolveToolId(),
    method: SUMMARIZE_METHOD,
    args: { notes: texts, max_words: maxWords },
  });
  // The matrix host unwraps the plugin's {success, tool, data} envelope, so
  // `reply` is usually the bare payload. Fall back to reply.data for hosts
  // that keep the envelope intact.
  const data =
    reply && typeof reply === "object" && reply.data !== undefined
      ? reply.data
      : reply;
  return (data ?? {}) as SummaryResult;
}
