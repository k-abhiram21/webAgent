# WebAgent · DocParse

DocParse extracts text from local documents. Open the desktop app, use the CLI, or let OpenCode request specific sections over MCP. Each interface uses the same Python library. No account or running model is needed.

## Desktop

On Linux, install Python 3.12, uv, Tesseract with English language data, Poppler utilities for original PDF previews, and wl-clipboard (Wayland) or xclip (X11) for CLI copying.

```sh
uv sync --locked --python 3.12
uv run docparse
```

Drop files into the window or use **Paste image**. Select a file, enter a page range, or filter sections by a phrase. **Copy preview** copies everything visible in the filtered preview. **Copy selection** copies highlighted text only. **Combine all documents** searches across imported files. Use **View original** for PDFs and images, including OCR checks. **Export** saves the displayed format. To reprocess a PDF, change mode before adding it again.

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

- **Auto** uses native PDF text and switches to Tesseract for sparse or broken pages. Images use English OCR. Low-confidence OCR is labeled. Even high-confidence results can contain mistakes.
- **Text** reads embedded PDF text only. **OCR** forces recognition, useful for pages that mix a text header and scanned content.
- **Layout** detects PDF tables and renders rows as Markdown. **Advanced** uses PyMuPDF4LLM for more complex PDFs. Both can miss figures or change reading order.
- DOCX, PPTX and XLSX use native Python format readers. Spreadsheet formulas depend on stored calculation results. CSV, TSV and common UTF-8 text files are also supported. Legacy binary Office formats are unsupported. Handwriting and equations need manual review. Embedded Office pictures are not processed.

## Optional local vision

For a handwritten screenshot or diagram, add the image as usual and click **Read page with local vision**. For a PDF, enter a single page number first. The result opens as a separate item, so you can compare it with ordinary OCR and **View original**. Verify table alignment, arrows, numbers and equations before relying on a transcription.

Install Ollama and a compatible local vision model separately. By default DocParse looks for `gemma4:e4b` in `~/.ollama/models`. To select another installed model or store, create `~/.config/docparse/vision.toml` (or use your XDG config directory):

```toml
models = "/absolute/path/to/ollama/models"
model = "gemma4:e4b"
```

```sh
docparse screenshot.png --mode vision
docparse notes.pdf --pages 4 --mode vision --private
```

Vision runs only when selected, including explicit MCP requests with `mode="vision"` on `read_image` or `read_document`. Each uncached batch starts a temporary Ollama process on loopback with cloud access and pruning disabled. No persistent system service is needed. The first request can take a minute or more. Cache entries depend on the selected model name and prompt. Clear the cache after replacing a model under the same tag.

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
