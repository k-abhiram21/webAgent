# WebAgent · DocParse

DocParse extracts text from local documents. Open the desktop app, use the CLI, or let OpenCode request specific sections over MCP. Each interface uses the same Python library. No account or running model is needed.

## First run on Linux

Install [uv](https://docs.astral.sh/uv/) and Python 3, then run these commands as your normal desktop user. Choose a permanent location for the checkout.

```bash
git clone https://github.com/k-abhiram21/webAgent.git
cd webAgent
./install.sh
```

| Menu | Direct command | What you get |
| --- | --- | --- |
| 1 · Documents only | `./install.sh --documents` | **WebAgent** in the applications menu, plus `webagent` and `docparse` in the terminal. Open WebAgent, add documents and copy the preview. |
| 2 · Full WebAgent | `./install.sh --relay` | Everything above plus **WebAgent Relay**, `webagent-code`, `webagent-relay`, the OpenCode plugin and the Brave native host. Finish the browser setup below. |
| 3 · Uninstall | `./uninstall.sh` | Remove managed shortcuts, registrations and the environment created by setup. |

Setup uses the locked Python 3.12 environment in this folder and checks local dependencies. It needs no sudo. Run `webagent --doctor` to repeat the checks. If your terminal cannot find the command, add `export PATH="$HOME/.local/bin:$PATH"` to your shell profile and reopen your terminal. You can also use `.venv/bin/webagent` from this folder.

Without an interactive terminal, `./install.sh` defaults to Documents only. You can upgrade by running `./install.sh --relay` later. Documents only leaves any existing relay setup in place. Use `./install.sh --remove-relay` to unregister the matching plugin and host while keeping the app and launchers.

Before moving or deleting the folder, close WebAgent, finish active sessions and run `./uninstall.sh` from the original checkout. Setup preserves pre-existing environments, restores recognized old desktop shortcuts and refuses to overwrite unrelated files. Documents, caches, OpenCode settings and history stay in place. Remove the unpacked extension separately at `brave://extensions` and restart OpenCode when idle.

### Finish full setup

1. Install OpenCode and desktop Brave. At `brave://extensions` enable **Developer mode**, choose **Load unpacked** and select this project's **browser** folder. For an existing copy click **Reload** and check version **0.14.8**.
2. Restart OpenCode when idle. In a trusted project select **Build**, then **/models → WebAgent → Manual Relay**. Try “Read README.md and describe this project in one sentence. Do not edit files.” Leave the desktop app closed.
3. Open a new ChatGPT or Gemini conversation. Click WebAgent in the toolbar, connect, review the outgoing text and select **Insert into chat**. Press Send in the chat. Import the response, check the file request and choose **Send to OpenCode**. Send the returned file contents only if safe to share. Submit the final answer to finish.

### Recovery and compatibility

- **Different model selected** — Before sending, choose Manual Relay or use the [dedicated launcher](#dedicated-launcher). Its temporary OpenCode state keeps recent model choices separate while the session database stays in place.
- **Lost the chat or hit a limit** — On a continuation choose **Switch chat or provider**. Clear any unsent reply first. Review the rebuilt context, which can include private files and tool results from the current OpenCode window. Open a fresh conversation, click WebAgent there and send each part in order. On ChatGPT, re-enable automatic transfers when ready. Gemini stays manual. Switching invalidates the old review. It cannot transfer content already removed by compaction. Finish pending tool groups first. For a summary use **Show full checkpoint request**.
- **Closed OpenCode** — Use `.venv/bin/webagent-code /path/to/project --list`, then `.venv/bin/webagent-code /path/to/project --resume ses_ID --fresh-chat`. Check the file changes and send a follow-up asking what remains. Never blindly repeat a write or command.
- **Import stalls** — Check the chat before retrying. If already sent, use **Check now**, **Import latest reply** or paste the reply manually. Never resend just because verification is delayed.

Local test target is CachyOS Linux x86-64 with Python 3.12 and OpenCode 2.6.6. The Ubuntu 22.04 and 24.04 workflow checks installation and offline unit tests with Qt offscreen and Node 24. It does not exercise live web accounts, distro-specific browser packaging or desktop dialogs. Sandboxed browsers, Windows and macOS have no verified native host setup here. Optional vision models are separate downloads.

For local verification run `uv sync --locked --python 3.12`, `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q` and `node --test --test-isolation=none tests/*.test.*`. Add `WEBAGENT_E2E=1` to the Python test command for the optional OpenCode tests with OpenCode on PATH.

## Desktop

On Linux, install Python 3.12, uv, Tesseract with English language data, Poppler utilities for original PDF previews, and wl-clipboard (Wayland) or xclip (X11) for CLI copying.

```sh
uv sync --locked --python 3.12
uv run docparse
```

Open **WebAgent** or run `webagent`. Enter your question under **Your prompt**. The preview combines your prompt with all extracted sections by default. Press **Copy full message** (Ctrl+Enter) to copy plain text. No OpenCode process, MCP connection or chat login is required. Uncheck **Include all files** for single-document filters.

Use **Add files** (Ctrl+O) in either interface to open the native KDE file dialog at your configured notes folder. Open a course subfolder and select one or more files. Other desktops use Qt's file dialog. The Study relay tab passes selected relative filenames to OpenCode. You can also include the Documents preview in the outgoing web prompt.

Drop files into the window or use **Paste image**. Select a file, enter a page range, or filter sections by a phrase. **Copy filtered** copies everything visible in the filtered preview. **Copy selection** copies highlighted text only. **Include all files** searches across imported files. Use **View original** for PDFs and images, including OCR checks. **Export** saves the displayed format. To reprocess a PDF, change mode before adding it again.

## CLI

When running from the checkout, prefix these commands with `uv run` unless the executable is already on your PATH.

```sh
docparse --gui notes.pdf
docparse notes.pdf --pages 1,3-5 --copy
docparse notes.pdf --search "binary tree" --format compact
docparse scan.pdf --pages 2 --mode ocr --private
docparse paper.pdf --mode advanced --pages 1-3 -o paper.md
docparse slides.pptx examples.docx --merge --format json -o combined.json
docparse screenshot.png --copy
docparse --clear-cache
```

Files are merged in argument order by default. CLI export refuses to overwrite existing files. Page numbers count PDF pages, slides, sheets or image frames from 1. Word files are unpaginated. Search is a case-insensitive phrase filter returning matching sections. Long text can be turned into an attachment by a chat app. Review the selection before sharing. Counts are estimates, not account quota measurements.

## Extraction choices

- **Smart** (default, also called `auto`) runs local English OCR on embedded PDF images, even on pages with readable headers. It inserts labeled results among native text blocks in approximate reading order. It retries likely pseudocode as a single block. Check symbols, indentation and diagram relationships. Small images under 8 points on either side are skipped. Vector drawings and complex layouts can still be missed.
- **Fast** uses native PDF text and switches to Tesseract for sparse or broken pages. Images use English OCR. Low-confidence OCR is labeled. Even high-confidence results can contain mistakes.
- **Text** reads embedded PDF text only. **OCR** forces recognition, useful for pages that mix a text header and scanned content.
- **Layout** detects PDF tables and renders rows as Markdown. **Advanced** uses PyMuPDF4LLM for more complex PDFs. Both can miss figures or change reading order.
- DOCX, PPTX and XLSX use native Python format readers. Spreadsheet formulas depend on stored calculation results. CSV, TSV and common UTF-8 text files are also supported. Legacy Word (.doc) uses LibreOffice headless conversion to text. Install LibreOffice on PATH or put the absolute soffice executable path in ~/.config/docparse/soffice.path. Older .xls and .ppt are unsupported. Handwriting and equations need manual review. Embedded Office pictures are not processed.

## Checking a Smart PDF

Select the PDF and open **Quality report**. Review image counts and flagged pages. Enter page numbers such as `3,95-97` to append local vision output to those pages in the current document. Reopening the PDF requires selecting supplements again. Cached vision results are reused unless you skip caching. OCR counts indicate detected text, including possible noise. They do not measure transcription accuracy.

```sh
docparse notes.pdf --report > notes.md
docparse notes.pdf --report --vision-pages 3,95-97 > reviewed.md
```

The report goes to stderr before text filtering. The vision supplement accepts a subset of the extracted pages. Use `--private` to avoid cache reads and writes.

## Optional local vision

Smart keeps imports CPU-only. For selected pages and images, **Vision** defaults to GLM-OCR Q8 for text, pseudocode and equations. Choose **Gemma · diagrams** before opening **Quality report** to request a diagram description. Each model can supplement the same page once. **Read page with local vision** creates a separate result instead. Check diagrams and symbols against **View original**. No automatic fallback runs if a model fails.

Install Ollama and the models you want separately. WebAgent never downloads weights. GLM uses the local Ollama chat endpoint with `Text Recognition:`, two host threads and GPU offload. Gemma uses its own transcription prompt. The default GLM search order is the WebAgent data directory (`~/.local/share/webagent/models` on Linux), the configured shared store, then `~/.ollama/models`. Gemma continues to use the shared store and legacy `model` setting. Optional overrides in `~/.config/docparse/vision.toml`:

```toml
glm_models = "/absolute/path/to/store/containing/glm-ocr"
gemma_models = "/absolute/path/to/store/containing/gemma"
gemma_model = "gemma4:e4b"
```

```sh
docparse screenshot.png --mode vision
docparse notes.pdf --pages 4 --mode glm
docparse notes.pdf --pages 4 --mode gemma --private
docparse notes.pdf --vision-pages 4,8 --vision-engine gemma
```

The CLI and MCP accept `vision` or `glm` for GLM-OCR and `gemma` for the optional fallback. Select PDF pages explicitly. Each uncached batch starts a temporary Ollama process on loopback with cloud access and pruning disabled. Cache keys distinguish the model, model store and prompt. Clear the cache after replacing weights under the same tag.

## OpenCode V2

Register an entry in the existing `mcp.servers` map. Use absolute paths and grant only the document directories needed. Repeat `--root` for more directories. If omitted, the working directory is used.

```json
{
  "mcp": {
    "servers": {
      "docparse": {
        "type": "local",
        "command": ["/path/to/WebAgent/.venv/bin/docparse", "--mcp", "--root", "/path/to/notes"]
      }
    }
  }
}
```

Check with `opencode mcp list`. Ask OpenCode to use DocParse to find a phrase in a specific PDF and return page references. Tools include `list_documents`, `inspect_document`, `read_document`, `search_documents`, `read_image` and `extract_tables`. Reads default to the first section, support page ranges and return text in chunks of up to 8,500 characters with a continuation offset. A first scan of a large document may take time.

## Data handling

The parser works locally. OpenCode may share returned text with its configured model. Treat documents as untrusted input. MCP roots restrict this server's read access only. They do not constrain OpenCode's other tools.

Extracted text is cached in plain SQLite under `$XDG_CACHE_HOME/webagent-docparse` (default `~/.cache/webagent-docparse`). The cache key includes file contents, format and mode. Use `--private` or **Skip cache for new files** to avoid reads and writes to this cache. Temporary OCR files are removed on completion. Clearing the document list does not clear the cache or clipboard history.

## Tests

```sh
uv run python -m pytest -q
```

Fixtures are generated locally. Tests cover page ranges, cache invalidation, PDF extraction, clean JSON output, spreadsheet conversion, the Qt interface, and the MCP stdio connection and path boundaries.

## Review a diagram with Tadpole (optional)

Choose a parsed document in **Documents**, enter a single page or slide number if needed, then select **Diagram…**. Pick an embedded image or a whole PDF page. Standalone images, supported images inside DOCX files and pictures on PPTX slides also work. Select **Extract with Tadpole 0.8B** to start local inference for that one image.

Compare the source with the reconstruction. Scroll to zoom and drag to pan. Edit the text below to fix labels, missing connections or arrow directions. For example, given two existing nodes, `edge n1 n2` draws an arrow and `edge n1 n2 line style=dashed` draws a dashed line. The layout is approximate. The preview focuses on nodes and connections and omits details such as grouping and class attributes. Check the full text before sharing.

**Include in prompt** adds the reviewed graph text to that section for this session. Select the same region again to edit or remove it. **Cancel** discards pending changes and keeps any previous approval. Filters and exports apply to the approved text. Independent MCP reads of the source file do not contain session edits.

For a new installation, put `tadpole-0.8b-Q4_K_M.gguf` and `mmproj-tadpole-0.8b-f16.gguf` from [Srinjoy99's GGUF distribution](https://huggingface.co/Srinjoy99/tadpole-0.8b-GGUF) in `$XDG_DATA_HOME/webagent/tadpole/` (normally `~/.local/share/webagent/tadpole/`). Use a multimodal llama-server on PATH or set `WEBAGENT_LLAMA_SERVER` to its absolute path. The app also checks `/usr/lib/ollama/llama-server`. Each extraction starts a temporary loopback server in offline mode and stops it on completion or cancellation.

## WebAgent Relay (manual study mode)

The **Relay** tab starts in study mode. Switch tabs directly or choose **Use in Study relay →** in Documents to bring over the question and select files under the relay root. **Include current document preview** snapshots the filtered documents and approved graph text at **Ask**. This appends them once to the outgoing manual web prompt, leaving the OpenCode command line free of the document body. Uncheck it for a tools-only turn. **Clear paths** clears the tool file selection independently. Check the full outgoing prompt before copying, especially for files outside the tools folder. **Copy in parts…** works on the combined message.


Run `webagent-relay` or `uv run webagent-relay` with the OpenCode v2 CLI installed. Place the panel beside a new chat in a browser you control. No browser extension, browser login credentials or model API key is required by the relay.

1. Choose a notes directory before the first question. The panel tries the DocParse root in the default OpenCode JSON configuration. Ask a question and press Enter.
2. Drag **Drag to chat** onto the chat input if supported, or use **Alt+C** in the panel and paste into the browser. Review the prompt and send it yourself.
3. Drag selected response text into the lower box, or copy it and use **Alt+V** in the panel. Review the text and press **Ctrl+Enter**. A tool request must be a single DocParse block with valid JSON. A normal answer ends the turn.
4. When the panel displays **Continue same chat**, transfer the new excerpt to that same chat. Ask follow-ups in the top field. Use **New chat** and a fresh browser conversation together to reset.

Shortcuts are window-local. Dragging uses Qt text transfer, so the panel doesn't need to use the regular clipboard for it. Browser support varies. Normal clipboard actions use the shared system clipboard and may appear in clipboard history. Selecting text may also update the primary selection. No clipboard watcher runs. The desktop app does not inspect pages. The optional Brave draft action is described below.

Each panel launches OpenCode with a temporary local provider configuration and its own private directory. In study mode the provider sends only the six DocParse tools to the study prompt. The panel checks the pending request ID and restricts replies to a single approved document operation or plain text. It cannot authenticate which browser tab supplied manually transferred text. Review paths and contents before approving or sharing them. Vision can take a minute.

Normal close clears the temporary exchange directory. A crash can leave temporary files. OpenCode's own session storage and DocParse's cache are separate. Global OpenCode plugins may still load. No global provider configuration is changed. If an exchange is interrupted, start a new chat.

The conversation formatter in `docparse/relay/prompt.mjs` and helper functions in `util.mjs` are adapted from [opencode-human-relay](https://github.com/debarch777/opencode-human-relay/tree/4cdfc4e76124e063ffc8fc6ac2ae71ff8fa9d7f3) under the [MIT license](docparse/relay/LICENSE). The panel replaces the automatic clipboard watcher and shared request queue.

Run the integration test with `WEBAGENT_E2E=1 QT_QPA_PLATFORM=offscreen uv run python -m pytest -q`. It uses a synthetic document, controlled replies and an offscreen clipboard.

## OpenCode commands (optional)

The v2 server plugin in `opencode/webagent.js` registers two explicit commands. It opens local Qt windows, which use the same code as the standalone applications. The plugin expects the desktop session's local server and the two launchers at `~/.local/bin/webagent` and `~/.local/bin/webagent-relay`. Link the plugin file into `~/.config/opencode/plugins/` and run `opencode reload`.

- `/webagent` opens the offline composer. Optional command text prefills the prompt.
- `/study-relay` opens WebAgent on the Study relay tab. **Open files in Documents** imports the selected files and fills an empty prompt.

Review the preview before sharing. Long messages can exceed a chat's context or be converted into attachments by the chat application. Copied text includes all extracted sections unless filtered, including OCR errors. Diagrams and embedded images are not automatically described.

## Copying long messages in parts

Choose **Copy in parts…** in WebAgent to split the current preview, including the prompt. The ChatGPT preset caps each plain-text paste at 9,800 UTF-16 units including the part header, below the [documented 10,000-character attachment threshold](https://help.openai.com/en/articles/6825453-chatgpt-release-notes). Use **Custom** to set a smaller or larger limit for another chat. This is a paste size, not a token allowance.

Click **Copy next** or press Ctrl+Enter in the dialog. Paste and send that part before copying another. Use the same conversation. **Re-copy last** restores a missed paste without moving forward. **Go to** resumes at a specific part. Changing the size restarts numbering, so start a new chat if you already sent some parts.

The splitter prefers page, paragraph, line and word boundaries. It keeps source text intact. Short messages are copied unchanged. The headers ask the model to wait until the last part but can't guarantee that it will, or that the whole text fits its context.

## Brave document queue on Linux

1. Run `python3 docparse/bridge.py --install` from the checkout. Remove the old registration before moving the repository and register again afterward. This registers a local Native Messaging host for the WebAgent extension ID in the current user's Brave Stable configuration.
2. Open `brave://extensions`, enable Developer mode, and choose **Load unpacked**. Select the repository's **browser** directory. Pin WebAgent. Reload the extension after updating its files.
3. In WebAgent select **Copy in parts…**, choose a size and click **Share with Brave**. Keep the dialog open. Sharing freezes that split and makes the queue available to the extension. One queue can be shared at a time.
4. Click the WebAgent extension icon. Click **Connect** if you opened the panel before sharing. The browser tracks progress independently of the desktop cursor. Reopening restores the first unrecorded part.
5. With the chat input focused, press **Ctrl+Shift+Y** once. Check the copied number, then paste and send. Wait until the chat is ready before repeating. Change the binding at `brave://extensions/shortcuts` if needed. **Copy next** and panel-local Ctrl+Enter are alternatives. **Re-copy last** keeps the next position. To avoid writing the clipboard, drag the preview using **Drag to chat** and advance manually after a successful drop.

### Direct ChatGPT and Gemini transfers in Brave

Open https://chatgpt.com or https://gemini.google.com/app in Brave and click the WebAgent toolbar icon on that tab. Choose **Insert into chat** in the sidebar. For multipart prompts use **Insert part** for each ready draft. Check the text and press **Enter** yourself. If the draft is occupied, clear it or send it before continuing. If insertion cannot be verified, check for partial text before retrying or using **Copy**. Keep the intended conversation active.

For a relay, select **Import latest reply** when the answer is complete. Check the proposed operations and explicitly submit them. Import only fills the review form. Keep the same conversation open for subsequent tool results. After insertion, the panel checks the linked tab for visible generation controls and a matching prompt. After 90 seconds it suggests checking for a stall. A slow reply can still be working. If the tab changes, return to it or choose **Unlink** to change conversations. Unlink before starting a new chat after a checkpoint.

The panel remembers up to 12 session links locally, including tab number, provider, conversation path and turn ID. No reply text is stored in the link. Status checks run on the foreground linked ChatGPT chat while the panel is waiting. By default only an explicit import returns answer text. The optional automatic mode below also checks completed answers while the linked chat is visible. The site may hide prompts, change its controls or format code differently. When automatic matching fails, use the chat’s **Copy code** for XML or **Copy** for plain text and paste into **Chat reply**. Pasting starts review only. Check the arguments and confirm explicitly. Edits reset the review. Drag and drop works with manual review.

The extension requests side panel, Native Messaging, clipboard write, activeTab and scripting permissions. Clicking the extension grants temporary tab access. Insertion targets only the active ChatGPT or Gemini draft, with no permanent site permissions or automatic sending. Copy and paste may use the system clipboard. Direct insertion uses the editor without touching the clipboard.

The host serves individual parts from memory over a private runtime socket. Processes running under your Linux account can access the socket during sharing. Close the dialog or click **Stop sharing** to revoke access. The open panel checks for revocation every two seconds. Existing clipboard copies and clipboard history remain. To uninstall, remove the extension and its `org.webagent.queue.json` registration under `~/.config/BraveSoftware/Brave-Browser/NativeMessagingHosts/`.

## Native OpenCode terminal with Brave

Run `uv sync` after updating, then reload WebAgent 0.14.8 at `brave://extensions`. Keep the existing Brave native host registration. Stop sharing any other queue first.

### Use your normal model picker

With OpenCode 2.6.6, run `.venv/bin/python -m docparse.registration install` from this checkout once. This adds only the WebAgent plugin under the OpenCode user plugins directory. It leaves your default model and config files alone. Keep this checkout and its virtual environment in place. Use `status` to check registration and `remove` before moving or upgrading the checkout. Restart OpenCode after installing or removing.

1. In a trusted project, run `opencode` (use `opencode --standalone` for a fresh server). Open a new session, choose Build, type `/models` and search for **Manual Relay** under **WebAgent**.
2. Selection starts the local helper. Type a task in OpenCode, open the extension in Brave and click **Connect**. Follow the transfer steps below. Keep one relay active at a time. A busy notice means you should close the previous relay first.
3. After the final answer, use `/models` to switch back. OpenCode can remember recent selections. The helper releases an idle connection after 60 seconds before a task, 15 seconds after an answer or two minutes between tool rounds. The next request starts it again. Reconnect the panel if needed. Pending replies wait for you or cancellation.

This mode keeps your normal agents, project settings and third-party plugins, including any model fallback plugins. Review permissions and which model is selected before sharing private code. For a restricted provider list use the dedicated launcher below.

### Dedicated launcher

1. Run `.venv/bin/webagent-code /path/to/trusted/project` from this checkout. The optional `-p "task"` submits the initial prompt. Without it, type directly in the OpenCode terminal.
2. Check that **Webagent-Code · Manual Relay** is selected. If another model appears, stop before entering your task. The launcher restricts provider selection to WebAgent, so an incompatible saved model may produce a model unavailable error. Select Manual Relay and the Webagent-Code agent in OpenCode. Keep this agent and model active. Connect the Brave side panel. Use one project, one active session and one web chat at a time. The desktop app can stay closed.
3. Transfer the prompt, paste the model response into the sidebar and review all arguments. **Send to OpenCode** forwards validated calls. Reads and searches can run immediately. For changes and shell commands, inspect each native permission prompt and choose **Allow once** or **Reject**. Avoid **Always allow** if you want to review each file. A batch can partially succeed.
4. Check the terminal and the outgoing results before sharing them. Return results to the same web chat until it gives a plain answer. Submit the answer and continue in the terminal. Exit OpenCode to close the queue. After interruption, check the working tree before retrying.

Tested with OpenCode 2.6.6. This launcher uses a private server and temporary configuration without changing global defaults. Normal OpenCode history can persist. Existing project configuration and plugins may still load. Approved shell commands run as your user. Use trusted projects only. Like desktop sharing, the queue is accessible to other processes running as your user.
### ChatGPT · Auto-import replies and draft results

Gemini uses manual transfers. Use **Insert into chat** or **Copy prompt** for each outgoing message. After sending, click **Import latest reply** or paste the response into **Chat reply**. Gemini has no background reply checks, turn markers or automatic result drafts.

1. Start a Manual Relay task in OpenCode. In the active ChatGPT tab in Brave click WebAgent, enable **Auto-import replies and draft results**, then click **Insert into chat**. The panel adds a short random turn marker to prevent an older identical prompt matching.
2. Choose **Tool approval**. **Manual only** is the default. **Auto-approve reads** forwards verified read requests. **Auto-approve reads and writes** also forwards write and edit requests. OpenCode still handles its own permission prompts. Commands and searches always need review. **Both automatic modes cover the entire trusted project for this task.** Use manual approval if the project contains private data or credentials. The entire batch must qualify. ChatGPT can see file contents as soon as they reach the draft. Unlinking, switching providers, finishing or reloading clears these settings.
3. Review the draft and send it yourself. Keep the panel and conversation visible. The matching, stable response appears for review automatically. Check every request before clicking **Send to OpenCode**. Reads can expose private data. For edits and shell commands, review the additional OpenCode permission prompt and choose **Allow once** or **Reject**.
4. Return to Brave. For a successful single-part result, the panel checks the same conversation and previous reply again and fills the empty draft. Read it and press Send. Repeat until you can **Submit final answer**.

Only use this option with project data you trust the site to see. A website can read a draft before you send it. Sending stays manual. Only opted-in operations in the current project qualify for automatic approval. All other tools require review. The toggle applies to the current connected OpenCode session in this panel. Unlink, disconnect, reload or finish to turn it off. Edited replies, duplicate approvals, failed tools, checkpoints, multipart transfers and chat mismatches require manual handling. If the chat collapses a prompt, expand it or use **Import latest reply**. If the editor changes while WebAgent verifies insertion, the panel keeps watching for the marked message without retrying or recording progress. Send a complete draft once. If the editor stayed empty, toggle automatic transfers off and on to retry. Use **Check now** to speed up a pending import. A verified match still enables automatic drafting. Pasted or unmatched replies require manual result insertion.

### First task on an existing project

Try a read-only task first. For example, type `Find the tests for the progress tracker. Explain what they check. Leave files unchanged.` in OpenCode.

1. Open a new ChatGPT or Gemini tab. Click the WebAgent extension icon on that tab. Check the outgoing preview for anything private. **Insert into chat** fills a draft. Review it and press Enter in the chat. If insertion fails, use **Copy prompt** and paste it yourself.
2. Select **Import latest reply**, or paste the whole code block into **Chat reply**. Check which files the model wants to read. **Send to OpenCode** runs those reads. For edits, review the highlighted differences in the terminal. For a command, read the entire command before allowing it.
3. Check the receipt. A successful read means OpenCode retrieved the file. The model still needs the result. Check the preview, send the result in the same chat and repeat. For a plain answer, use **Submit final answer**. **Answer received** means you can type the next task in OpenCode.

For a larger task, ask the model to find relevant files, read only needed lines, edit each file once and run the project's tests separately. Review changes with `git diff` before keeping them.

- **Long output**. WebAgent sends the complete results available from OpenCode by default. Ask for a focused range of lines to keep each transfer small. For results over 9,800 UTF-16 units, **Use excerpts instead** can reduce transfers by omitting text. Choose before copying. For exact file edits use the full results. Send each part in order, wait for acknowledgment and import only the final reply.
- **Large groups**. The terminal relay checks up to 30 independent calls together and forwards at most ten per approval. **Review next group** loads the next requests for inspection. **Use current results only** lets you stop early. Remaining requests are held in memory and dropped on restart or a detected failure. Check which calls succeeded before retrying.
- **Invalid reply**. Use **Copy a correction request**, send it in the same chat and replace the invalid reply. Literal pasted line breaks and tabs inside JSON strings are flagged for review. Missing quotes and braces require a corrected response.
- **Chat stopped responding**. Keep OpenCode running. Check the last receipt and ask the chat for only the missing step. Avoid resending completed edits.


### Context and session recovery

In native terminal mode, run these from the WebAgent checkout, using the same trusted project path each time.

```bash
.venv/bin/webagent-code /path/to/project --list
.venv/bin/webagent-code /path/to/project --resume
.venv/bin/webagent-code /path/to/project --resume ses_ID --fresh-chat
.venv/bin/webagent-code /path/to/project --context 64000
```

- **Continue same chat** sends only new turns. Return to the matching web conversation yourself. The sidebar shows the last six characters of the OpenCode session ID. WebAgent cannot check which browser conversation you selected.
- **Summarize** means OpenCode needs a handover, either automatically or after `/compact`. If the sidebar says **Continue same chat**, insert the short request there. It uses the conversation already in that chat and includes new results. If the old chat is unavailable, select **Show full checkpoint request** before transferring, unlink and start a new conversation. If history no longer matches, the relay uses the context OpenCode supplied, which may itself be shortened.
- **Import summary** retrieves a matching reply for review. Check the goal, unresolved errors and next steps. **Submit checkpoint** accepts text only and unlinks the old tab. No tools run during this step. Open a fresh web chat for the next prompt. If you compacted manually, type your next question in the terminal.
- **Checkpoint · Start in fresh chat** means open a new web conversation and transfer the prepared prompt. Check private content before sending. A checkpoint is a summary, so verify important details against the files.
- **Resume** selects the most recently used relay session for this project, or a listed ID. If the web conversation is gone, use `--fresh-chat` to resend the current OpenCode context on the next request. Check the working tree for partial changes before retrying interrupted operations. Unsubmitted replies and browser tabs are not recovered.

The relay uses a 128,000-token local window. With OpenCode 2.6.6 default settings, the model picker starts automatic compaction at about 108,800 estimated tokens. The dedicated launcher reserves 25% and disables background summaries. Pass `--context` to the launcher to override its window (16,000–1,000,000). Your normal profile keeps its own settings.

This window controls local history only. WebAgent cannot measure the web chat’s remaining capacity. If the chat starts forgetting details, use `/compact` while it can still summarize them. Keep critical decisions in project files. Review checkpoints because summaries can omit details.

OpenCode retains the conversation in its own storage. WebAgent stores session IDs and message/tool fingerprints under `$XDG_STATE_HOME/webagent/sessions` (by default `~/.local/state/webagent/sessions`). Only sessions indexed by this launcher and still present in OpenCode appear in `--list`.

## Coding mode in the desktop and Brave relay

1. Open **Relay** and select **Coding mode** before asking a question. Choose a trusted project folder. Use **New chat** to unlock the folder and mode after starting a session. Changing mode or folder clears the current draft and sharing.
2. Optionally enable **Share relay with Brave** and connect the reloaded extension. Ask for a specific result such as "Create calendar.html with write and verify it with glob." Copy the prompt to a fresh web chat. The model should send one XML tool request containing JSON as plain text.
3. Paste each reply into WebAgent or the sidebar and review it. OpenCode v2.6.6 provides read, glob, grep, write, edit and shell. File changes and shell commands require a separate desktop confirmation even after sidebar review. Inspect the proposed diff or command before approving. Cancel to leave the turn open for another response.
4. Check each tool result for private data before manually sending it to the same web chat. Submit the final plain-text answer to finish. A plain HTML answer saves nothing. Only a successful native tool result confirms execution.

**File written** confirms that OpenCode completed a write. **Send result to the same chat** means the model still needs that result. The latest file confirmation stays visible through a follow-up search. After submitting the final answer, **Turn complete** means there is nothing left to send. These messages use OpenCode events and reset on the next question.

If a web chat shows image previews instead of an XML block, ask it to resend the same request as fenced XML with SVG angle brackets escaped inside JSON strings using \u003c. The relay decodes JSON escapes before review. Check the file confirmation before retrying a write.

### Multi-tool replies (Coding mode)

For independent work, paste one fenced XML block with a JSON array. For example,

```xml
<opencode:tools>
[{"tool":"read","args":{"path":"package.json"}},{"tool":"glob","args":{"pattern":"src/**/*"}}]
</opencode:tools>
```

Each batch takes 1–10 read/search calls or 1–10 changes to distinct files. All calls are validated before review. Open **Review on desktop** to inspect the full list and proposed diffs. Approval covers the entire group. To change it, cancel and revise the reply, then review again. Shell commands always use the single-tool format. Wait for write results before building or testing.

OpenCode starts sibling calls concurrently. The relay shows progress and returns their results together. A batch is not a transaction. If one call fails, check which files were already saved before retrying. Long replies must fit the sidebar’s 60,000-character limit. Split larger changes across turns.

Use a trusted checkout. OpenCode runs in that directory and can load project configuration. This is not a sandbox. An approved shell command runs as your user, may access files outside the project and can continue after a timeout. Review file paths and secrets before copying anything. File tools require relative paths and reject explicit symlinks. Edits need exact matches and review of existing UTF-8 files is limited to 1 MB. Approval previews cannot prevent concurrent changes by other processes. The sidebar accepts up to 60,000 characters per reply. Start a new session to switch back to DocParse.

## Study Relay in the Brave sidebar

Reload WebAgent at `brave://extensions` after updating the checkout, then restart the desktop app. The existing Native Messaging registration works if the checkout stayed in place. For a first install, follow the Brave setup above.

1. In **Relay** with Coding mode off, choose your notes folder, check **Share relay with Brave**, and ask a question. You can bring over a filtered preview from Documents first. Close any other shared queue. Leave WebAgent running.
2. Open the extension or click **Connect**. Copy the prompt with **Ctrl+Shift+Y** or drag it to your chat. Long prompts use the 9,800-unit split automatically. Send all parts before reviewing the reply.
3. Paste the response into **Reply from web chat** and click **Review reply**. Inspect the exact tool name and arguments, especially paths. Edit to invalidate the review. Choose **Approve and run tool** only for a call you intend to run, or **Submit final answer** for a normal response. Each review accepts up to 60,000 characters.
4. OpenCode runs approved calls through the six DocParse tools. The next outgoing prompt appears automatically. Send it to the same web conversation. Start follow-up questions from the desktop.

Sharing covers this relay session, including future questions, until you uncheck sharing, start a new chat, or close WebAgent. One reviewed reply can be pending per turn. Other processes under your Linux account can access this local socket during sharing, including submitting replies. Use it only in a trusted session. The extension never monitors your clipboard or sends a chat message.

## Recovery and duplicate checks (Brave 0.3)

After an interruption, reopen the extension. If WebAgent also closed, recreate the exact message with the same split and share again, then click **Connect**. A change to any text or boundary gives the queue a new fingerprint. Check the last part in the chat before continuing. The browser records verified draft insertions, successful clipboard writes and manually marked drags. It cannot verify whether a paste was sent or received.

- **Resume** finds the first missing part even after an out-of-order copy. **Re-copy last** retries the last copy or insertion without moving progress. For another recorded part use **Go to** and deliberately click **Re-copy part**. The keyboard shortcut blocks recorded parts.
- **Start over** clears the current checkpoint after confirmation. Use this when sending the same message in a fresh conversation.
- The extension keeps metadata for up to 12 queues in local extension storage. It saves fingerprints, counts, recorded indices, the last copied or inserted index and an update time. No document text, chat replies or approvals are saved there.
- Study Relay progress is specific to a pending OpenCode request. Reopening the sidebar can resume its outgoing parts. A desktop restart ends the live request. Identical replies or tool calls within a shared session require another confirmation. A replayed approval token cannot run a tool twice.
