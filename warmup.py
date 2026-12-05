"""Loads the models into memory in the background at startup, so the first
question does not wait for them. Quiet, and harmless if Ollama is not ready."""
import threading

import config


def _load(make_client):
    try:
        client = make_client()
        # an empty message list only loads the model; same context size as the chat, so no reload later
        client.chat(model=config.MODEL, messages=[], keep_alive=config.KEEP_ALIVE,
                    options={"num_ctx": config.CONTEXT_WINDOW})
        client.embed(model=config.EMBED_MODEL, input=["warm up"], keep_alive=config.KEEP_ALIVE)
    except Exception:
        pass                      # the first question will report any real problem


def start(make_client):
    if not config.WARM_UP:
        return None
    thread = threading.Thread(target=_load, args=(make_client,), daemon=True)
    thread.start()
    return thread
