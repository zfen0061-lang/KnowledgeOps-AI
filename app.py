import os
from pathlib import Path

from decouple import config
from theflow.settings import settings as flowsettings

os.environ.setdefault("NO_PROXY", "localhost,127.0.0.1,::1")

KH_APP_DATA_DIR = getattr(flowsettings, "KH_APP_DATA_DIR", ".")
KH_GRADIO_SHARE = getattr(flowsettings, "KH_GRADIO_SHARE", False)
GRADIO_TEMP_DIR = os.getenv("GRADIO_TEMP_DIR", None)
# override GRADIO_TEMP_DIR if it's not set
if GRADIO_TEMP_DIR is None:
    GRADIO_TEMP_DIR = os.path.join(KH_APP_DATA_DIR, "gradio_tmp")
    os.environ["GRADIO_TEMP_DIR"] = GRADIO_TEMP_DIR


def main():
    mode = flowsettings.KH_ACCESS_MODE
    if flowsettings.KH_ENABLE_ALEMBIC:
        from alembic.config import Config
        from alembic.runtime.migration import MigrationContext
        from alembic.script import ScriptDirectory
        from ktem.db.engine import engine

        config_file = Path(__file__).resolve().with_name("alembic.ini")
        with engine.connect() as conn:
            current = set(MigrationContext.configure(conn).get_current_heads())
        if current != set(
            ScriptDirectory.from_config(Config(str(config_file))).get_heads()
        ):
            raise RuntimeError(
                "Run python -m alembic upgrade head before starting KnowledgeOps AI."
            )

    if mode == "public_demo":
        from ktem.pages.public_demo import make_public_demo

        make_public_demo().queue(max_size=24).launch(
            server_name=config("GRADIO_SERVER_NAME", default="127.0.0.1"),
            max_file_size=1,
            blocked_paths=[str(flowsettings.KH_APP_DATA_DIR)],
            share=False,
        )
        return

    from ktem.main import App

    app = App()
    demo = app.make()
    auth = None
    if mode == "multiuser":
        from ktem.db.access import authenticate, bind_authenticated_events
        from ktem.db.engine import engine
        from ktem.db.models import User
        from sqlmodel import Session, select

        with Session(engine) as session:
            if not session.exec(select(User.id).limit(1)).first():
                raise RuntimeError(
                    "Set the initial administrator password or migrate existing users."
                )
        auth = authenticate
        bind_authenticated_events(demo, app.user_id, app.admin_event_ids)

    if config("KO_MARKET_UPDATES", default=True, cast=bool):
        from scripts.sync_market import start_market_updates

        start_market_updates()
    demo.queue().launch(
        favicon_path=app._favicon,
        inbrowser=config("KH_OPEN_BROWSER", default=False, cast=bool),
        server_name="127.0.0.1"
        if mode == "local"
        else config("GRADIO_SERVER_NAME", default="127.0.0.1"),
        auth=auth,
        allowed_paths=["libs/ktem/ktem/assets"]
        + ([GRADIO_TEMP_DIR] if mode == "local" else []),
        blocked_paths=[str(flowsettings.KH_APP_DATA_DIR)]
        if mode == "multiuser"
        else [],
        share=False,
    )


if __name__ == "__main__":
    main()
