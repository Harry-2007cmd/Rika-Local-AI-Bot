"""Central settings for Rika. Change things here, not in the code."""

# --- Model ---
MODEL = "qwen3:4b"          # must match `ollama list`
OLLAMA_HOST = "http://localhost:11434"
THINKING = True             # Qwen3 "thinking" mode: on = better answers, slower (say "think mode off" or type /think for fast replies)

# Generation options (kept modest for an RTX 3050 6 GB)
TEMPERATURE = 0.7
CONTEXT_WINDOW = 6144       # tokens; room for chat history + document excerpts

# --- Speed ---
KEEP_ALIVE = "30m"          # how long Ollama keeps the models loaded after the last question
WARM_UP = True              # load the models in the background at startup
QUICK_ROUTES = True         # obvious questions skip the model's "where to look" step
QUICK_SMALL_TALK = True     # greetings are answered without thinking mode
SPEAK_EARLY_CHARS = 50      # long first sentence: start speaking at a comma after this many characters (0 = off)

# --- Conversation ---
MAX_HISTORY_MESSAGES = 20   # older turns are dropped to keep replies fast

# --- Screen ---
SHOW_STATUS = False                # True = also show what Rika is doing behind the answer (for testing)

# --- Persona ---
ASSISTANT_NAME = "Rika"
SYSTEM_PROMPT = (
    f"You are {ASSISTANT_NAME}, a friendly, concise personal AI assistant that runs "
    "on the user's own computer and is given document excerpts or web results when "
    "a question needs them. Keep answers short and clear, since "
    "they may be spoken aloud. If you do not know something, say so instead of guessing. "
    "Reply with the answer itself: never describe your steps, your instructions, how you "
    "searched or how results were ranked."
)

# --- Permissions and memory (milestone 5) ---
# "allow" = just do it, "ask" = ask you first, "deny" = never.
# Your own answers are saved in data/permissions.json and override these.
PERMISSION_DEFAULTS = {"web": "ask", "documents": "allow"}
MEMORY_MAX_ITEMS = 40              # facts Rika keeps when you say "remember that ..."
MEMORY_MAX_CHARS = 200             # length limit of one fact

# --- Voice input (speech to text) ---
START_IN_VOICE_MODE = False
SAMPLE_RATE = 16000          # Hz, what Whisper expects
INPUT_DEVICE = None          # None = default microphone; or a device number from `python -m sounddevice`

# Accuracy ladder (bigger = more accurate but slower / more memory):
#   "small"  <  "medium"  <  "large-v3-turbo" (best balance)  <  "large-v3"
WHISPER_MODEL = "large-v3-turbo"
WHISPER_DEVICE = "auto"      # "auto" tries the GPU first and falls back to CPU; or "cpu" / "cuda"
WHISPER_LANGUAGE = "en"      # None = auto-detect
WHISPER_BEAM_SIZE = 5        # higher = more accurate, a little slower
# Words Whisper often gets wrong; a short hint improves recognition of them.
WHISPER_HINT = "Conversation with Rika, a personal AI assistant. Topics: Python, Ollama, database, PDF."

# --- Voice output (text to speech, Piper) ---
SPEAK_IN_TEXT_MODE = False   # typing: Rika answers silently (use /mute to toggle)
SPEAK_IN_VOICE_MODE = True   # talking: Rika speaks replies (say "mute" / "unmute")
PIPER_VOICE = "voices/en_US-amy-medium.onnx"   # run `python download_voice.py` once

# --- Router: decides per question between chat, documents, web, or both ---
ROUTER_HINT_SCORE = 0.5            # document pieces above this are shown to the router as clues
ROUTER_STRONG_DOC = 0.72           # a match this good always uses the documents
ROUTER_MAX_TOKENS = 200            # length limit of the router's answer

# --- Web search (milestone 4) ---
WEB_ENABLED = True                 # False = never go online
WEB_BACKENDS = ["google", "brave", "duckduckgo", "startpage", "mojeek", "yahoo"]   # tried in this order until one works
GOOGLE_BROWSERS = ["msedge", "chrome", "chromium"]   # browser used for Google; the first one that starts
GOOGLE_SHOW_BROWSER = False        # True = always show the search window
GOOGLE_VERIFY_WAIT = 90            # seconds to wait while you pass a "are you human" check (0 = skip Google instead)
GOOGLE_TIMEOUT = 12                # seconds to wait for the results page
GOOGLE_COUNTRY = "in"              # country the results are tailored to
WEB_ENGINE_REST = 300              # seconds a failed engine is skipped, so you do not wait for it again
WEB_FETCH = 10                     # results collected from the search engine
WEB_TOP = 4                        # results kept after filtering and ranking
WEB_READ_PAGES = 2                 # how many of the best pages Rika opens to read
WEB_EXCERPT_CHARS = 900            # text taken from each opened page
WEB_TIMEOUT = 8                    # seconds to wait for one search engine
WEB_TOTAL_TIMEOUT = 20             # give up trying engines after this many seconds
WEB_PAGE_TIMEOUT = 6               # seconds to wait for a page
WEB_CACHE_SECONDS = 600            # repeat searches within 10 minutes reuse the earlier result
WEB_W_RELEVANCE, WEB_W_TRUST, WEB_W_ENGINE = 0.45, 0.3, 0.15   # ranking weights (relevance, site trust, engine order)
WEB_W_AGREE = 0.1                  # bonus when other sites say the same thing
WEB_W_FRESH = 0.1                  # bonus for newer results on news-like questions
WEB_PER_SITE = 2                   # most results kept from one website
WEB_MIN_RELEVANCE = 0.15           # results less relevant than this are dropped
TRUSTED_DOMAINS = []               # your own extra trusted sites, e.g. ["chitkara.edu.in"]
BLOCKED_DOMAINS = []               # sites Rika must never use

# --- Documents (milestone 3) ---
AUTO_INDEX = True                  # watch the Documents folder in the background and index new/changed files
AUTO_INDEX_INTERVAL = 5            # seconds between checks; a file must be unchanged for one check before it is read
DOCUMENT_FOLDERS = ["Documents"]   # the ONLY folders Rika may read (inside the project folder)
EMBED_MODEL = "nomic-embed-text"   # run once: ollama pull nomic-embed-text
CHUNK_SIZE = 800                   # characters per piece
CHUNK_OVERLAP = 150                # characters shared between neighbouring pieces
SEARCH_TOP_K = 4                   # how many pieces to give the model
SEARCH_MIN_SCORE = 0.6             # 0-1; raise if unrelated files show up, lower if it misses
SHOW_SCORES = False                 # show match scores next to file names (for tuning; set False for the demo)
