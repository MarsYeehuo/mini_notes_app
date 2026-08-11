# Mini Notes with LLM Summary

一个本地可运行的 Anna App 示例，完整演示 Anna 平台模型：

- **Notes 持久化**通过 Anna storage **Host API** 完成（`anna.storage.get` / `anna.storage.set`），不依赖 localStorage / IndexedDB / React state。
- **LLM Summary** 摘要并非在前端本地计算，而是通过 `anna.tools.invoke` → 本地 bundled **Executa Tool** → 反向 JSON-RPC `sampling/createMessage` → Host LLM 生成（本地可用 `--mock-sampling` / `--mock-llm` fixture 模拟）。
- 全程**无需真实 Anna 账号、无需 LLM API key、无需联网**。

```
┌────────────────────────── iframe (bundle) ──────────────────────────┐
│  UI ── anna.storage.get/set ──▶  Host storage (本地 harness: legacy  │
│  UI ── anna.tools.invoke ─────▶  bundled Executa (notes-summarizer)  │
└──────────────────────────────────────────────────────────────────────┘
                                           │ sampling/createMessage (reverse RPC)
                                           ▼
                              Host LLM bridge (mock/real)
```

## 功能

- **创建笔记**：输入文字保存；空输入不保存；保存后输入框清空。每条笔记含**内容 + 添加顺序**。
- **查看列表**：每条笔记显示**添加顺序**（`#1` `#2` `#3`…，即 storage 数组中的位置）、内容；无笔记时显示空状态。
- **删除笔记**：删除后列表立即更新，并通过 `anna.storage.set` 写回 host。
- **LLM 总结**：Summarize 按钮 → `anna.tools.invoke` → bundled Executa → 反向 `sampling/createMessage` → host LLM（或本地 mock）。
- 所有读写均通过 `anna.storage.*` 完成，应用不感知后端是本地 legacy runtime_state 还是生产 APS KV。

## 关键概念关系

- **`manifest.json`** — Anna App 清单：声明 `schema`、`permissions`、`required_executas`、`ui.bundle`、`ui.views`、`ui.host_api`（storage / tools / window / llm）、dev fixtures。`bundled:notes-summarizer` 是发布时才解析成真实 tool_id 的占位符。
- **`app.json`** — 应用元数据 + `bundled_executas`：把 manifest 里的 `bundled:notes-summarizer` handle 映射到本地 `executas/notes-summarizer` 目录。
- **`bundle/`** — Vite 构建出的前端静态产物（`index.html` + JS/CSS），harness 从该目录伺服。
- **`executas/notes-summarizer`** — 本地 Executa Tool 源码（Python + vendored `executa-sdk`），通过 stdio JSON-RPC 运行，`describe()` 声明 `host_capabilities: ["llm.sample"]`。
- **Anna storage / APS KV** — 生产环境下 notes 存于 APS KV；本地 harness 用 in-memory runtime_state（`--storage legacy`）。应用只依赖 `anna.storage.*`，不感知后端差异。
- **sampling** — Executa 不持有模型 key，反向调用 host 的 `sampling/createMessage` 让 host 代为采样；本地可用 `--mock-sampling fixture.jsonl` 离线模拟。
- **binary archive** — 将 Executa 打包为自包含二进制的发布产物：根目录 `manifest.json`（含 `runtime.binary.entrypoint`）+ 可执行文件，供三平台分发。

## 项目结构

```
mini-notes-app/
├── manifest.json                  # Anna App 清单
├── app.json                       # 应用元数据 + bundled_executas
├── package.json                   # 前端工程（vite + @anna-ai/cli）
├── index.html
├── src/                           # 前端源码
│   ├── main.ts                    # DOM + 事件绑定 + anna 连接
│   ├── anna.ts                    # Anna 类型、SDK 加载、tool_id 解析
│   ├── storage.ts                 # 通过 anna.storage.* 的 notes CRUD
│   ├── summarize.ts               # 通过 anna.tools.invoke 的 summary
│   └── style.css
├── executas/notes-summarizer/     # 本地 Executa Tool
│   ├── notes_summarizer_plugin.py # stdio JSON-RPC 插件（summarize + sampling）
│   ├── executa.json               # tool_id / distribution 配置
│   └── pyproject.toml
├── vendor/executa-sdk/            # 复刻的 executa_sdk Python SDK
├── fixtures/sampling.jsonl        # --mock-sampling / --mock-llm 双形态 fixture
├── scripts/
│   ├── test_sampling.sh           # 后端 sampling 本地验收脚本
│   └── build_binary.py            # 三平台二进制打包脚本
├── .github/workflows/release.yml  # GitHub Actions 三平台发布
└── vite.config.ts                 # 输出到 bundle/，关闭 minify 便于 ACL 校验
```

## 环境要求

- Node.js 18+（构建前端、运行 CLI）
- Python 3.11+ 与 `uv`（CLI 以 uv 拉起 python Executa）
- `@anna-ai/cli`（作为 devDependency，见下）

Windows 路径参考：若 `uv` 位于用户 `Scripts` 目录，需先执行以下命令将其加入 `PATH`：
`export PATH="/c/Users/<you>/AppData/Roaming/Python/Python311/Scripts:$PATH"`。

## 安装依赖

```bash
cd mini-notes-app
npm install          # vite + typescript + @anna-ai/cli
python -m pip install uv -i https://pypi.org/simple
npx anna-app doctor  # 检查环境
```

> 任意终端均可使用 `npx anna-app ...`，或直接用下方的 npm scripts（`npm run dev:off` 等价于
> `npx anna-app dev --no-llm --slug mini-notes`）。
>
> 首次运行 `anna-app dev` 会通过 `uvx` 拉取 `anna-app-runtime-local` 运行时包，请等待其下载完成。

## 构建前端 bundle

```bash
npm run build        # vite build → bundle/（manifest.ui.bundle.entry = index.html）
```

> `vite.config.ts` 关闭了 minify：`anna-app validate --strict` 会在产物 JS 里
> grep `anna.<ns>.<method>(` 进行 host_api ACL 校验，代码压缩会导致该校验失效。

## 静态校验

```bash
npm run validate     # npx anna-app validate --strict
```

通过标准：无 error、无 warning。

## 运行 UI harness（无 LLM）

```bash
npm run dev:off      # anna-app dev --no-llm
```

打开 `http://localhost:5180`（dashboard 页面，iframe 内即 App UI）。

**为什么在 `--no-llm` 下点 Summarize 预期会报错**：UI 的 summary 依赖
`anna.tools.invoke → Executa → sampling/createMessage`，host LLM bridge 才是真正的
采样方。`--no-llm` 下 harness 的 LLM bridge 被置为 `off`，收到 sampling 请求即返回
`llm_disabled` / `harness started with --no-llm`（经 bridge 包装成 `-32000` 或
`-32603` 的 error），插件因此无法取回摘要。这说明摘要并非在前端本地生成，而是必须经后端 sampling 链路获取；
完整运行演示请见下一节 `--mock-sampling`。

> 前置条件：manifest 的 `ui.host_api` 必须声明 `llm: ["complete"]`。Executa 的
> `sampling/createMessage` 会被 host 映射为一次 `llm.complete` 调用，并经 app 的
> dispatcher 做 ACL 检查；若 manifest 未授权，会先报
> `[-32603] manifest does not grant 'llm.complete'`（permission_denied），不会到达
> LLM bridge。

## UI 端到端 mock 演示（可选）

若希望在浏览器中实际获取摘要（而非只看到报错），可用 mock LLM bridge 代替真实 LLM：

```bash
npm run dev:mock   # anna-app dev --mock-llm fixtures/sampling.jsonl
```

打开 `http://localhost:5180`，加 note 后点 **Summarize with LLM**，应显示 mock-model 的摘要。

> fixture 里有两个条目，分别供两条 mock 链路使用：
> `ns:"sampling",method:"createMessage"`（`executa dev --mock-sampling` 的 SamplingBridge）
> 和 `ns:"llm",method:"complete"`（harness 的 LlmBridge，`result` 需为 MCP 形状且原样透传）。

## 后端 Executa sampling 验收（离线）

```bash
npm run executa:mock   # anna-app executa dev --mock-sampling fixtures/sampling.jsonl
```

或一键运行完整验收脚本（覆盖 describe / health / mock invoke / 离线失败）：

```bash
bash scripts/test_sampling.sh
```

该脚本会生成证据到 `test-artifacts/`：

```
01-describe.json           MANIFEST：host_capabilities=["llm.sample"]，tools=["summarize"]
02-health.json             health 正常
03-summarize-mock.json     invoke summarize 命中 fixture，返回 mock-model 摘要
04-summarize-offline.json  --no-sampling 下调用失败（摘要不会在本地生成）
```

## 手动测试 Executa JSON-RPC

至少覆盖 `initialize` / `describe` / `invoke`（逐行发送 JSON-RPC over stdio）：

```bash
cd executas/notes-summarizer
python notes_summarizer_plugin.py <<'EOF'
{"jsonrpc":"2.0","method":"initialize","id":1,"params":{"protocolVersion":"2.0"}}
{"jsonrpc":"2.0","method":"describe","id":2}
{"jsonrpc":"2.0","method":"invoke","id":3,"params":{"tool":"summarize","arguments":{"notes":["买牛奶","约牙医"],"max_words":50}}}
{"jsonrpc":"2.0","method":"shutdown","id":4}
EOF
```

预期与评估：

- `initialize`（v2）应回 `protocolVersion:"2.0"` 且 **`client_capabilities.sampling={}`**（声明会用反向采样）。
- `describe` 应回完整 MANIFEST：`name=tool-test-notes-summarizer-12345678`、
  `host_capabilities:["llm.sample"]`、`tools:[{name:"summarize", parameters:[...]}]`
  （`parameters` 为 Anna Executa 的 `parameters[]` 形态，不是 MCP `input_schema`）、`runtime`。
- `invoke` 在此裸 stdio 环境下没有 host 响应 sampling 请求，会等待或失败，而不会在本地生成摘要
  ——这证明摘要只能来自 sampling 链路。若要看到成功路径，可使用
  `anna-app executa dev --mock-sampling fixtures/sampling.jsonl`（见上一节），
  返回的即 fixture 摘要文本。

## 如何确认存储使用 `anna.storage.*`

三路证据：

1. **代码**：`src/storage.ts` 的 `loadNotes/saveNotes/addNote/removeNote` 全部通过
   `anna.storage.get/set` 读写 `mini-notes:notes`，没有任何 localStorage/IndexedDB。
   `manifest.json` 声明 `permissions: ["storage.read","storage.write"]` 且
   `ui.host_api.storage: ["get","set"]`。
2. **dashboard RPC 日志**：运行 `npm run dev:off` 后，**dashboard 页面自带日志面板**（iframe
   下方），UI 增删 note 时实时打印每条 RPC，例如 `→ req storage.set {"key":"mini-notes:notes",...}`
   与 `← res ok storage.set {...}`。
3. **recording**：点 dashboard 的 **"record"** 按钮录制、操作 UI（增/删）、再点
   "stop"，浏览器会下载 `harness-<时间戳>.jsonl`，每行一条，含
   `{"kind":"req","ns":"storage","method":"set","args":{...}}`——可作为 storage 读写的 recording 证据。

> 注意：iframe 的 storage 调用通过 SDK 以 **postMessage** 传输（而非 HTTP fetch），因此浏览器
> **Network 面板看不到** storage 请求体；请用 dashboard 日志面板或录制文件取证。

## 如何确认 summary 经由 `anna.tools.invoke → Executa → sampling/createMessage`

- `src/summarize.ts` 调用 `anna.tools.invoke({ tool_id: resolveToolId(), method: "summarize", args: { notes, max_words } })`。
- Executa 的 `_summarize()` 调用 `sampling.create_message(...)`（见
  `executas/notes-summarizer/notes_summarizer_plugin.py`），`metadata` 里带
  `executa_invoke_id` 便于审计。
- `anna-app executa dev --mock-sampling fixtures/sampling.jsonl` 的 `invoke summarize`
  输出即 fixture 文本（"proving the Executa issued sampling/createMessage"）——mock bridge
  只有匹配到真正的 `sampling/createMessage` 反向请求才会命中该文本；在 `--no-sampling` 下调用会报错，
  证明摘要不会在本地生成。

## 本机二进制打包脚本

```bash
python scripts/build_binary.py                 # 自动识别本机平台
python scripts/build_binary.py --platform darwin-arm64   # 指定平台（CI 用）
```

脚本行为：

1. 自动识别宿主平台（`darwin-arm64` / `darwin-x86_64` / `windows-x86_64`）。
2. 在项目级虚拟环境 `.venv-build` 中安装并运行 PyInstaller，将插件打包为 `--onefile` 二进制。
3. 在归档根目录写入 `manifest.json`（含 `runtime.binary.entrypoint`），POSIX 下置可执行位。
4. 打包为 `<tool_id>-<platform>.tar.gz`（macOS）或 `.zip`（Windows）。
5. 对产物二进制发送 `describe` JSON-RPC 做 smoke test。

产物示例：

```
dist/tool-test-notes-summarizer-12345678-windows-x86_64.zip
   ├── tool-test-notes-summarizer-12345678.exe
   └── manifest.json        # runtime.binary.entrypoint
```

## GitHub Actions release workflow

`.github/workflows/release.yml` 在**一次触发**内构建并上传三平台 release assets：

- 触发：`workflow_dispatch`（手动），或创建 GitHub Release（`release.created`）。
- 矩阵：`darwin-arm64`（macos-14）/ `darwin-x86_64`（macos-15 经 Rosetta 运行）/ `windows-x86_64`（windows-latest）。
- 产物（Release assets）：
  - `tool-test-notes-summarizer-12345678-darwin-arm64.tar.gz`
  - `tool-test-notes-summarizer-12345678-darwin-x86_64.tar.gz`
  - `tool-test-notes-summarizer-12345678-windows-x86_64.zip`
- 每个 job 会从**最终归档**里解出二进制做 `describe` JSON-RPC smoke test，
  并同时上传 workflow artifact（仅辅助，不作为 release 替代）。
- workflow 顶层声明 `permissions: contents: write`，使 `softprops/action-gh-release@v2`
  有权把资产写入 Release（默认只读 `GITHUB_TOKEN` 会报 `Resource not accessible`）。

## 验收标准对照

对照 11 步验收标准的对应操作：

1. **安装依赖** — `npm install`
2. **构建前端 bundle** — `npm run build`
3. **`validate --strict`** — `npm run validate`
4. **`anna-app dev --no-llm`** — `npm run dev:off`（等价 `npx anna-app dev --no-llm --slug mini-notes`）
5. **创建/删除 notes，确认使用 `anna.storage.*`** — UI 操作 + dashboard 日志面板 / record 录制（见"如何确认存储"）
6. **点 Summarize → 预期 `[-32603] harness started with --no-llm`** — 步骤 4 的浏览器里点按钮
7. **`executa dev --mock-sampling`** — `npm run executa:mock`，或 `bash scripts/test_sampling.sh`
8. **确认发起过 `sampling/createMessage`** — `test-artifacts/03-summarize-mock.json` 的 fixture 文本 + 离线对照
9. **手动测试 JSON-RPC initialize/describe/invoke** — 见"手动测试 Executa JSON-RPC"
10. **本机二进制打包** — `python scripts/build_binary.py`，检查 archive 根 `manifest.json`
11. **审阅 workflow 一次发布三平台 assets** — 见"GitHub Actions release workflow"
