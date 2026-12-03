# Rika-Local-AI-Bot

A fully local personal AI assistant (text and voice now, document search next). Runs on your own PC through Ollama, nothing leaves the machine.

## Setup (Windows)

```powershell
cd "D:\Rika Bot"
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python download_voice.py      # one time, downloads the Piper voice (~60 MB)
```

Make sure Ollama is running and both models are installed:

```powershell
ollama pull qwen3:4b
ollama pull nomic-embed-text   # small model used for document search (~270 MB)
```

## Run

```powershell
python main.py
```

Commands inside the chat:


| Command | What it does |
|---|---|
| `/voice` | Toggle voice input: press Enter, speak, press Enter again. In voice mode say "text mode" to go back to typing, "mute" / "unmute" to turn spoken replies off / on, "think mode on" / "think mode off" to switch thinking, "goodbye" to quit. Every typed command below also has a spoken version, so you never need to leave voice mode |
| `/mute` | Toggle spoken replies for the current mode (off by default in text mode, on in voice mode) |
| `/index` | Scan the `Documents` folder (only new or changed files are processed). In voice mode say "update documents" |
| `/docs` | List indexed documents. `/docs off` / `/docs on` stops or restarts using them. In voice mode say "list documents" |
| `/clear` | Reset the conversation |
| `/think` | Toggle Qwen3 thinking mode (in voice mode say "think mode on" / "think mode off") |
| `/exit` | Quit |

Settings (model, persona, Whisper size, voice file) live in `config.py`.

### Keeping downloads off the C: drive
Speech models are stored in `D:\Rika Bot\models\huggingface` (git-ignored). To also keep pip's temporary files off C: while installing, use `pip install --no-cache-dir -r requirements-gpu.txt`.

### Better speech recognition
The default is `large-v3-turbo` (about 1.6 GB, downloaded on first `/voice`). It uses your NVIDIA GPU if it can, otherwise the CPU. For GPU speed run `pip install -r requirements-gpu.txt`. If it is too slow or uses too much memory, set `WHISPER_MODEL = "small"` or `"medium"` in `config.py`.

### Document search
Put PDF, Word (DOCX), PowerPoint (PPTX), TXT or Markdown files in `D:\Rika Bot\Documents` and type `/index`. After that just ask questions normally: Rika looks for matching passages, shows which files she checked, and names the file she used in her answer.

- Rika can only read the folders listed in `DOCUMENT_FOLDERS` in `config.py` (by default just `Documents`). She never edits or deletes files.
- Your documents are git-ignored, so they are not uploaded to GitHub.
- Scanned PDFs and images (no selectable text) are not supported yet.
- If unrelated files keep showing up, raise `SEARCH_MIN_SCORE` in `config.py` (e.g. 0.6); if she misses things that are in your files, lower it (e.g. 0.4).

### Spoken versions of every command (voice mode)
| Typed | Say |
|---|---|
| `/mute` | "mute" / "unmute" |
| `/think` | "think mode on" / "think mode off" |
| `/clear` | "clear conversation" / "start over" |
| `/index` | "update documents" |
| `/docs` | "list documents" |
| `/docs on` / `/docs off` | "documents on" / "documents off" |
| `/voice` (turn off) | "text mode" |
| `/exit` | "goodbye" / "quit" |

Say the command on its own, not inside a longer sentence.

## Roadmap

1. Text chat loop (done)
2. Voice loop: faster-whisper in, Piper out (done)
3. Document / PDF search (this milestone)
4. Tool calling (web search)
5. Permissions and memory
