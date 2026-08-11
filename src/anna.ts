// Anna App Runtime connection + Executa handle to tool id resolution.

export interface InvokeReply {
  success?: boolean;
  tool?: string;
  data?: unknown;
  [k: string]: unknown;
}

export interface Anna {
  storage: {
    get(params: { key: string }): Promise<{ value?: unknown }>;
    set(params: { key: string; value: unknown }): Promise<unknown>;
  };
  tools: {
    invoke(params: {
      tool_id: string;
      method: string;
      args: Record<string, unknown>;
    }): Promise<InvokeReply>;
  };
  window: {
    set_title(params: { title: string }): Promise<unknown>;
  };
}

declare global {
  interface Window {
    anna?: Anna;
    // Written by `anna-app apps publish` / dev into bundle/anna-tool-ids.js.
    // Maps bundled-executa handle → server-minted tool_id.
    __ANNA_TOOL_IDS__?: Record<string, string>;
  }
}

// Must stay in sync with: manifest.json required_executas + ui.host_api.tools,
// executa.json "tool_id", pyproject [project].name, and the Executa's
// describe() MANIFEST["name"].
export const EXECUTA_HANDLE = "notes-summarizer";
export const DEV_FALLBACK_TOOL_ID = "tool-test-notes-summarizer-12345678";

export function resolveToolId(): string {
  return window.__ANNA_TOOL_IDS__?.[EXECUTA_HANDLE] ?? DEV_FALLBACK_TOOL_ID;
}

const SDK_URL = "/static/anna-apps/_sdk/latest/index.js";

let runtimePromise: Promise<Anna> | null = null;

export function connect(): Promise<Anna> {
  if (!runtimePromise) {
    runtimePromise = (async () => {
      // The SDK is served by the harness at a runtime URL; Vite must not try
      // to resolve or bundle it.
      const mod = await import(/* @vite-ignore */ SDK_URL);
      const anna: Anna = await mod.AnnaAppRuntime.connect();
      window.anna = anna;
      return anna;
    })().catch((err) => {
      runtimePromise = null;
      throw err;
    });
  }
  return runtimePromise;
}
