"""Document search: reads files from the allowed folders, splits them into
chunks, embeds them with a local Ollama embedding model and finds the chunks
that best match a question. Read-only: Rika never changes or deletes files."""
import json
import os
import queue
import threading
import time

import numpy as np

import config

ROOT = os.path.dirname(os.path.abspath(__file__))
INDEX_DIR = os.path.join(ROOT, "data")
META_FILE = os.path.join(INDEX_DIR, "doc_index.json")
VECTORS_FILE = os.path.join(INDEX_DIR, "doc_vectors.npy")
SUPPORTED = {".pdf", ".txt", ".md", ".docx", ".pptx"}

# nomic-embed-text works best with these task prefixes
DOC_PREFIX, QUERY_PREFIX = "search_document: ", "search_query: "


# ---------- reading files ----------

def allowed_folders():
    return [os.path.realpath(os.path.join(ROOT, f)) for f in config.DOCUMENT_FOLDERS]


def is_allowed(path):
    """True only for files that really live inside an allowed folder."""
    real = os.path.realpath(path)
    return any(os.path.commonpath([real, folder]) == folder for folder in allowed_folders())


def find_files():
    files = []
    for folder in allowed_folders():
        if not os.path.isdir(folder):
            continue
        for dirpath, _dirs, names in os.walk(folder):
            for name in names:
                path = os.path.join(dirpath, name)
                if (os.path.splitext(name)[1].lower() in SUPPORTED
                        and not name.startswith("~$")      # Word lock files
                        and is_allowed(path)):
                    files.append(path)
    return sorted(files)


def read_pages(path):
    """Return a list of (page_number or None, text)."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        import pymupdf

        pymupdf.TOOLS.mupdf_display_errors(config.SHOW_STATUS)
        with pymupdf.open(path) as pdf:
            return [(i + 1, page.get_text()) for i, page in enumerate(pdf)]
    if ext == ".pptx":
        from pptx import Presentation

        slides = []
        for i, slide in enumerate(Presentation(path).slides):
            texts = [shape.text_frame.text for shape in slide.shapes if shape.has_text_frame]
            if slide.has_notes_slide:
                texts.append(slide.notes_slide.notes_text_frame.text)
            slides.append((i + 1, "\n".join(texts)))
        return slides
    if ext == ".docx":
        import docx

        d = docx.Document(path)
        parts = [p.text for p in d.paragraphs]
        for table in d.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text for cell in row.cells))
        return [(None, "\n".join(parts))]
    with open(path, encoding="utf-8", errors="ignore") as f:
        return [(None, f.read())]


def split_text(text, size, overlap):
    """Split into chunks of about `size` characters, breaking at whitespace."""
    text = " ".join(text.split())
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            space = text.rfind(" ", start + size // 2, end)
            if space != -1:
                end = space
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return [c for c in chunks if len(c) > 20]


# ---------- the index ----------

class DocumentIndex:
    def __init__(self, client):
        self.client = client
        self.chunks = []           # list of {"file", "page", "text"}
        self.files = {}            # relative path -> modified time
        self.unreadable = {}       # files with no text / read errors -> modified time (not retried until changed)
        self.vectors = np.zeros((0, 0), dtype=np.float32)
        # background scanning
        self.lock = threading.Lock()          # guards the swap of chunks + vectors
        self.update_lock = threading.Lock()   # only one scan at a time
        self.busy = threading.Event()         # set while Rika is listening or replying: the scan waits
        self.notes = queue.SimpleQueue()      # messages from the background scan, shown at the next prompt
        self._stop = threading.Event()
        self._thread = None
        self.allowed = lambda: True           # permission check: no scanning while documents are blocked
        self._load()

    # -- saving / loading --
    def _load(self):
        try:
            with open(META_FILE, encoding="utf-8") as f:
                meta = json.load(f)
            vectors = np.load(VECTORS_FILE)
        except (OSError, ValueError):
            return
        if meta.get("model") != config.EMBED_MODEL or len(meta["chunks"]) != len(vectors):
            return                 # built with another model: rebuild on next /index
        self.chunks, self.files, self.vectors = meta["chunks"], meta["files"], vectors

    def _save(self):
        os.makedirs(INDEX_DIR, exist_ok=True)
        with open(META_FILE, "w", encoding="utf-8") as f:
            json.dump({"model": config.EMBED_MODEL, "files": self.files,
                       "chunks": self.chunks}, f)
        np.save(VECTORS_FILE, self.vectors)

    # -- embeddings --
    def _embed(self, texts, polite=False):
        out = []
        for i in range(0, len(texts), 32):
            while polite and self.busy.is_set() and not self._stop.is_set():
                time.sleep(0.5)      # let the chat / speech models have the GPU first
            resp = self.client.embed(model=config.EMBED_MODEL, input=texts[i:i + 32],
                                     keep_alive=config.KEEP_ALIVE)
            out.extend(resp["embeddings"])
        v = np.asarray(out, dtype=np.float32)
        norms = np.linalg.norm(v, axis=1, keepdims=True)
        return v / np.maximum(norms, 1e-9)

    # -- building --
    def is_stale(self):
        """Cheap check (no embedding): has anything in the folders been added, changed or removed?"""
        found = {os.path.relpath(p, ROOT): os.path.getmtime(p) for p in find_files()}
        known = {**self.files, **self.unreadable}
        return found != known

    def update(self, log=print):
        """Scan the allowed folders; embed only new or changed files."""
        with self.update_lock:
            self._update(log)

    # -- background scanning --
    def start_background(self, interval=5):
        """Watch the folders in a background thread. Waits until files stop changing
        (so half-copied files are not read) and until Rika is idle, then updates quietly."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._watch, args=(interval,), daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _signature(self):
        sig = {}
        for p in find_files():
            try:
                st = os.stat(p)
                sig[os.path.relpath(p, ROOT)] = (st.st_mtime, st.st_size)
            except OSError:
                pass
        return sig

    def _watch(self, interval):
        last = None
        while not self._stop.wait(interval):
            try:
                if not self.allowed() or not self.is_stale():
                    last = None
                    continue
                sig = self._signature()
                if sig != last:          # still changing (or first sighting): check again next round
                    last = sig
                    continue
                while self.busy.is_set() and not self._stop.is_set():
                    time.sleep(0.5)
                lines = []
                self.update(log=lines.append)
                self.notes.put(lines)
                last = None
            except Exception as err:
                self.notes.put([f"(automatic document scan paused: {err}. "
                                f"Is '{config.EMBED_MODEL}' installed? /index tries again)"])
                return

    def _update(self, log):
        found = {os.path.relpath(p, ROOT): p for p in find_files()}
        if not found:
            log(f"(no documents found - put PDF/DOCX/PPTX/TXT/MD files in: "
                f"{', '.join(config.DOCUMENT_FOLDERS)})")
        keep = [i for i, c in enumerate(self.chunks)
                if c["file"] in found and self.files.get(c["file"]) == os.path.getmtime(found[c["file"]])]
        removed = sorted(set(self.files) - set(found))
        indexed = {c["file"] for c in self.chunks}
        # new, changed, or never read successfully (e.g. a reader was missing last time)
        previous_bad = self.unreadable
        changed = [rel for rel, p in found.items()
                   if (rel not in indexed or self.files.get(rel) != os.path.getmtime(p))
                   and previous_bad.get(rel) != os.path.getmtime(p)]   # don't nag about the same unreadable file

        new_chunks = []
        self.unreadable = {rel: m for rel, m in previous_bad.items()
                           if rel in found and m == os.path.getmtime(found[rel])}
        for rel in changed:
            try:
                pages = read_pages(found[rel])
            except ModuleNotFoundError as err:
                log(f"  skipped {rel}: {err} - run: pip install -r requirements.txt")
                self.unreadable[rel] = os.path.getmtime(found[rel])
                continue
            except Exception as err:
                log(f"  skipped {rel}: {err}")
                self.unreadable[rel] = os.path.getmtime(found[rel])
                continue
            pieces = [{"file": rel, "page": page, "text": t}
                      for page, text in pages
                      for t in split_text(text, config.CHUNK_SIZE, config.CHUNK_OVERLAP)]
            if not pieces:
                log(f"  {rel}: no text found (scanned PDF or image? those are not supported)")
                self.unreadable[rel] = os.path.getmtime(found[rel])
            else:
                log(f"  {rel}: {len(pieces)} pieces")
            new_chunks.extend(pieces)

        if new_chunks:
            log(f"  embedding {len(new_chunks)} pieces with {config.EMBED_MODEL} ...")
            new_vectors = self._embed([DOC_PREFIX + c["text"] for c in new_chunks], polite=True)
        else:
            new_vectors = None

        old_vectors = self.vectors[keep] if keep else None
        parts = [v for v in (old_vectors, new_vectors) if v is not None and len(v)]
        vectors = np.vstack(parts) if parts else np.zeros((0, 0), dtype=np.float32)
        chunks = [self.chunks[i] for i in keep] + new_chunks
        indexed = {c["file"] for c in chunks}
        with self.lock:            # swap everything at once so a search never sees a half-updated index
            self.vectors, self.chunks = vectors, chunks
            self.files = {rel: os.path.getmtime(p) for rel, p in found.items() if rel in indexed}
        self._save()
        for rel in removed:
            log(f"  removed {rel} (no longer in the folder)")
        log(f"(documents ready: {len(self.files)} files, {len(self.chunks)} pieces)")

    # -- searching --
    def search(self, question, min_score=None):
        """Return the best matching chunks (each with a 'score'), best first."""
        if min_score is None:
            min_score = config.SEARCH_MIN_SCORE
        with self.lock:
            chunks, vectors = self.chunks, self.vectors
        if not len(chunks):
            return []
        q = self._embed([QUERY_PREFIX + question])[0]
        scores = vectors @ q
        best = np.argsort(-scores)[:config.SEARCH_TOP_K]
        return [dict(chunks[i], score=float(scores[i]))
                for i in best if scores[i] >= min_score]

    def file_list(self):
        counts = {}
        with self.lock:
            chunks = self.chunks
        for c in chunks:
            counts[c["file"]] = counts.get(c["file"], 0) + 1
        return sorted(counts.items())


def source_label(chunk):
    name = os.path.basename(chunk["file"])
    if not chunk.get("page"):
        return name
    unit = "slide" if name.lower().endswith(".pptx") else "p."
    return f"{name} {unit}{chunk['page']}" if unit == "p." else f"{name} slide {chunk['page']}"


def unique_sources(chunks):
    """One entry per file, with its pages: 'report.pdf (p.4, 7, 24)'."""
    pages = {}
    for c in chunks:
        name = os.path.basename(c["file"])
        pages.setdefault(name, [])
        if c.get("page") and c["page"] not in pages[name]:
            pages[name].append(c["page"])
    out = []
    for name, nums in pages.items():
        if not nums:
            out.append(name)
        else:
            unit = "slide " if name.lower().endswith(".pptx") else "p."
            out.append(f"{name} ({unit}{', '.join(str(n) for n in sorted(nums))})")
    return out


def build_context(chunks):
    """Text block given to the model with the matching excerpts."""
    lines = ["Excerpts from the user's own documents that may help answer the next question:"]
    for n, c in enumerate(chunks, 1):
        lines.append(f"[{n}] ({source_label(c)}) {c['text']}")
    lines.append(
        "If these excerpts answer the question, base your answer on them and name the "
        "file you used, for example: (from notes.pdf). If they are not relevant, ignore "
        "them and answer normally without mentioning them. Never invent file names."
    )
    return "\n".join(lines)
