"""Offline model startup for the local-only ETF preview. Does not use MySQL."""

import os
import socket
import subprocess
import sys
import webbrowser
from pathlib import Path


def run():
    root = Path(__file__).resolve().parents[1]
    os.chdir(root)
    sys.path[:0] = [str(root), str(root / "libs/ktem"), str(root / "libs/kotaemon")]
    preview = root.parent / "work" / "experience"
    if not preview.is_dir():
        preview = root / "ktem_app_data" / "local-preview"
    os.environ.update(
        KH_DATABASE_BACKEND="sqlite",
        KH_ACCESS_MODE="local",
        KH_APP_DATA_DIR=str(preview),
        KH_FIRST_SETUP="False",
        NO_PROXY="localhost,127.0.0.1,::1",
        GRADIO_ANALYTICS_ENABLED="False",
        HF_HUB_OFFLINE="1",
        KO_MARKET_UPDATES="False",
        PYTHONUTF8="1",
    )
    print("Starting KnowledgeOps AI on localhost. Press Ctrl+C to stop.")
    from tokenizers import Tokenizer
    import nltk
    import gradio.networking as networking
    import httpx

    def offline(*args, **kwargs):
        raise OSError("Preview skips optional model downloads")

    Tokenizer.from_pretrained = offline
    nltk.download = lambda *args, **kwargs: False
    networking.url_ok = lambda url: httpx.head(url, timeout=40).is_success
    import app
    from ktem.main import App

    instance = App()
    demo = instance.make()
    for port in range(7900, 7930):
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
                break
            except OSError:
                continue
    else:
        raise RuntimeError("No free preview port between 7900 and 7929")
    demo.queue().launch(
        server_name="127.0.0.1",
        server_port=port,
        share=False,
        allowed_paths=[str(root / "libs/ktem/ktem/assets"), app.GRADIO_TEMP_DIR],
        blocked_paths=[str(root / ".env")],
        prevent_thread_lock=True,
        inbrowser=False,
        favicon_path=instance._favicon,
    )
    url = f"http://127.0.0.1:{port}/?view=pulse"
    response = httpx.get(url, timeout=30, trust_env=False)
    response.raise_for_status()
    print("HTTP", response.status_code, "ready")
    print(url)
    webbrowser.open(url)
    demo.block_thread()


if __name__ == "__main__":
    # Gradio reads component sources with the interpreter's default encoding.
    # Setting PYTHONUTF8 inside run() only affects future child processes.
    if not sys.flags.utf8_mode:
        try:
            sys.exit(subprocess.call([sys.executable, "-X", "utf8", "-u", *sys.argv]))
        except KeyboardInterrupt:
            sys.exit(130)
    run()
