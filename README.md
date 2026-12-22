# Local Document MCP

A Python prototype for turning a PDF statement into a validated local ledger.
Extraction, OCR, Decimal arithmetic, source references and SQLite writes are
handled deterministically. An optional Ollama client calls six tools over MCP
and can propose transaction categories. Validation is checked again at import,
and OCR results stay pending for human review.

The demo uses generated fictional statements. The included transaction parser
supports the fictional fixture format. The manual text-extraction command can
inspect other PDFs, while transaction parsing rejects unsupported layouts.

## Get the code

```sh
git clone https://github.com/Parimal7/local-document-mcp.git
cd local-document-mcp
```

## Setup on macOS

Install [Homebrew](https://brew.sh/) if needed, then run from the repository root:

```sh
brew install python@3.12 tesseract
python3.12 -m venv .venv
source .venv/bin/activate
cd document_tasks
python -m pip install -r requirements.lock
python fixtures.py
python -m unittest discover -v
```

Tesseract is used for the scanned-PDF test. No Ollama server or API key is needed
for the deterministic suite. The generated fixture PDFs stay in `output/pdf/`.

## Try the deterministic path

```sh
python cli.py validate output/pdf/valid.pdf
python cli.py import output/pdf/valid.pdf
python cli.py validate output/pdf/wrong-total.pdf
python cli.py validate output/pdf/scanned.pdf
```

The last two examples demonstrate a reconciliation failure and an OCR review
hold. Results and the local test ledger are written to `results/manual/`.

## Try the MCP endpoint

From `document_tasks/` with the environment activated:

```sh
python agent.py server --work /tmp/local-document-mcp-demo --document valid
```

The server waits for MCP JSON-RPC on stdio. Configure the same command and
arguments in a compatible client to inspect its tools. It binds the session to
one selected fictional fixture and stores action records under `--work`.

For the optional local model experiment, install Ollama from
[ollama.com](https://ollama.com/) and start it on localhost. Then:

```sh
ollama pull qwen3.5:4b-q4_K_M
python agent.py run --run-name demo --only digital-import
```

Use a new run name when repeating an experiment. The run stores model and MCP
traces locally under `results/`. Connecting a cloud client to the MCP server
can send returned data to that client's provider. Keep any real inputs and
local outputs outside version control.
