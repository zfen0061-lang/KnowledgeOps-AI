from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from theflow.settings import settings


def build_engine(url):
    if not url:
        raise RuntimeError(
            "Configure DATABASE_URL (or DEMO_DATABASE_URL for public_demo)."
        )
    url = make_url(url)
    if url.get_backend_name() == "sqlite":
        return create_engine(url, connect_args={"timeout": 30}, hide_parameters=True)
    if url.drivername != "mysql+pymysql" or not url.database:
        raise ValueError("Use a mysql+pymysql URL with a database name.")
    if url.username is None or url.username.lower() == "root":
        raise ValueError("Use a separate MySQL application account.")
    return create_engine(
        url.update_query_dict({"charset": "utf8mb4"}),
        pool_size=5,
        max_overflow=10,
        pool_timeout=30,
        pool_pre_ping=True,
        pool_recycle=1800,
        isolation_level="READ COMMITTED",
        hide_parameters=True,
    )


engine = build_engine(settings.KH_DATABASE)
