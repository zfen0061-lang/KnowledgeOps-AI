"""Open the preloaded Windows demo using the existing local model and Python environment."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener


def local_port(preferred=0):
    with socket.socket() as listener:
        try:
            listener.bind(("127.0.0.1", preferred))
        except OSError:
            listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def main():
    project = Path(__file__).resolve().parents[1]
    work = project.parent / "work"
    demo = project / "ktem_app_data" / "research-acceptance"
    model_server = work / "llama" / "llama-server.exe"
    weights = work / "Qwen2.5-1.5B-Instruct-Q4_K_M.gguf"
    for path in (model_server, weights, demo / "user_data" / "research.sqlite3"):
        if not path.is_file():
            raise SystemExit(f"Required local demo file was not found: {path}")

    browser_port = local_port(int(os.getenv("KNOWLEDGEOPS_PREVIEW_WEB_PORT", "7862")))
    model_port = local_port(int(os.getenv("KNOWLEDGEOPS_PREVIEW_MODEL_PORT", "0")))
    model_url = f"http://127.0.0.1:{model_port}"
    env = os.environ.copy()
    env.update(
        PYTHONPATH=os.pathsep.join(
            str(project / "libs" / lib) for lib in ("kotaemon", "ktem")
        ),
        PYTHONUNBUFFERED="1",
        PYTHONUTF8="1",
        NO_PROXY=",".join(
            filter(None, [env.get("NO_PROXY"), "localhost,127.0.0.1,::1"])
        ),
        GRADIO_SERVER_NAME="127.0.0.1",
        GRADIO_SERVER_PORT=str(browser_port),
        KH_APP_DATA_DIR=str(demo),
        KH_ACCESS_MODE="local",
        KH_DATABASE_BACKEND="sqlite",
        KH_GRADIO_SHARE="false",
        KH_OPEN_BROWSER="false" if "--headless" in sys.argv[1:] else "true",
        HF_HUB_OFFLINE="1",
        USE_LOW_LLM_REQUESTS="true",
        LOCAL_CHAT_MODEL="qwen2.5-1.5b-instruct",
        LOCAL_CHAT_BASE_URL=f"{model_url}/v1",
    )
    opener = build_opener(ProxyHandler({}))
    with (work / "preview-model.log").open("w", encoding="utf-8") as log:
        model = subprocess.Popen(
            [
                str(model_server),
                "-m",
                str(weights),
                "--alias",
                env["LOCAL_CHAT_MODEL"],
                "--host",
                "127.0.0.1",
                "--port",
                str(model_port),
                "-c",
                "8192",
                "-t",
                "6",
                "--parallel",
                "1",
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        try:
            for _ in range(25):
                if model.poll() is not None:
                    raise SystemExit(f"The local model exited. See {log.name}.")
                try:
                    with opener.open(f"{model_url}/health", timeout=1) as health:
                        if health.status == 200:
                            break
                except (URLError, TimeoutError):
                    pass
                time.sleep(1)
            else:
                raise SystemExit(
                    f"The local model did not become ready. See {log.name}."
                )
            print(f"Starting KnowledgeOps AI at http://127.0.0.1:{browser_port}/", flush=True)
            return subprocess.run(
                [sys.executable, "-u", "app.py"], cwd=project, env=env
            ).returncode
        except KeyboardInterrupt:
            return 0
        finally:
            if model.poll() is None:
                model.terminate()
                model.wait(timeout=10)


if __name__ == "__main__":
    raise SystemExit(main())
