import os
from importlib.metadata import version
from inspect import currentframe, getframeinfo
from pathlib import Path

from decouple import config
from ktem.utils.lang import SUPPORTED_LANGUAGE_MAP
from theflow.settings.default import *  # noqa

cur_frame = currentframe()
if cur_frame is None:
    raise ValueError("Cannot get the current frame.")
this_file = getframeinfo(cur_frame).filename
this_dir = Path(this_file).parent

# change this if your app use a different name
KH_PACKAGE_NAME = "kotaemon_app"
KH_APP_NAME = "KnowledgeOps AI"

KH_APP_VERSION = config("KH_APP_VERSION", None)
if not KH_APP_VERSION:
    try:
        # Caution: This might produce the wrong version
        # https://stackoverflow.com/a/59533071
        KH_APP_VERSION = version(KH_PACKAGE_NAME)
    except Exception:
        KH_APP_VERSION = "local"

KH_GRADIO_SHARE = config("KH_GRADIO_SHARE", default=False, cast=bool)
KH_ENABLE_FIRST_SETUP = config("KH_ENABLE_FIRST_SETUP", default=False, cast=bool)
KH_ACCESS_MODE = config("KH_ACCESS_MODE", default="multiuser").strip().lower()
if KH_ACCESS_MODE not in {"local", "public_demo", "multiuser"}:
    raise ValueError("KH_ACCESS_MODE must be local, public_demo or multiuser.")
KH_DEMO_MODE = KH_ACCESS_MODE == "public_demo"
KH_PUBLIC_DEMO_OWNER = config("KH_PUBLIC_DEMO_OWNER", default="default")
KH_OLLAMA_URL = config("KH_OLLAMA_URL", default="http://localhost:11434/v1/")

# App can be ran from anywhere and it's not trivial to decide where to store app data.
# So let's use the same directory as the flowsetting.py file.
KH_APP_DATA_DIR = Path(
    config(
        "KH_DEMO_DATA_DIR" if KH_DEMO_MODE else "KH_APP_DATA_DIR",
        default=str(this_dir / "ktem_app_data" / ("public-demo" if KH_DEMO_MODE else "platform")),
    )
).resolve()
KH_APP_DATA_EXISTS = KH_APP_DATA_DIR.exists()
KH_APP_DATA_DIR.mkdir(parents=True, exist_ok=True)

# User data directory
KH_USER_DATA_DIR = KH_APP_DATA_DIR / "user_data"
KH_USER_DATA_DIR.mkdir(parents=True, exist_ok=True)

# markdown output directory
KH_MARKDOWN_OUTPUT_DIR = KH_APP_DATA_DIR / "markdown_cache_dir"
KH_MARKDOWN_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# chunks output directory
KH_CHUNKS_OUTPUT_DIR = KH_APP_DATA_DIR / "chunks_cache_dir"
KH_CHUNKS_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# zip output directory
KH_ZIP_OUTPUT_DIR = KH_APP_DATA_DIR / "zip_cache_dir"
KH_ZIP_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# zip input directory
KH_ZIP_INPUT_DIR = KH_APP_DATA_DIR / "zip_cache_dir_in"
KH_ZIP_INPUT_DIR.mkdir(parents=True, exist_ok=True)

# HF models can be big, let's store them in the app data directory so that it's easier
# for users to manage their storage.
# ref: https://huggingface.co/docs/huggingface_hub/en/guides/manage-cache
os.environ.setdefault("HF_HOME", str(KH_APP_DATA_DIR / "huggingface"))
os.environ.setdefault("HF_HUB_CACHE", str(KH_APP_DATA_DIR / "huggingface"))
os.environ.setdefault("FASTEMBED_CACHE_PATH", str(this_dir / "ktem_app_data" / "fastembed"))
os.environ.setdefault("MPLCONFIGDIR", str(KH_APP_DATA_DIR / "matplotlib"))
os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(this_dir / "ktem_app_data" / "tokenizer"))

# doc directory
KH_DOC_DIR = this_dir / "docs"

KH_MODE = "dev"
KH_SSO_ENABLED = config("KH_SSO_ENABLED", default=False, cast=bool)

KH_FEATURE_CHAT_SUGGESTION = config(
    "KH_FEATURE_CHAT_SUGGESTION", default=False, cast=bool
)
KH_FEATURE_USER_MANAGEMENT = KH_ACCESS_MODE == "multiuser"
KH_USER_CAN_SEE_PUBLIC = False
KH_FEATURE_USER_MANAGEMENT_ADMIN = str(
    config("KH_FEATURE_USER_MANAGEMENT_ADMIN", default="admin")
)
KH_FEATURE_USER_MANAGEMENT_PASSWORD = str(
    config("KH_FEATURE_USER_MANAGEMENT_PASSWORD", default="")
)
KH_DATABASE_BACKEND = config("KH_DATABASE_BACKEND", default="mysql").strip().lower()
if KH_DATABASE_BACKEND not in {"mysql", "sqlite"}:
    raise ValueError("KH_DATABASE_BACKEND must be mysql or sqlite.")
KH_ENABLE_ALEMBIC = KH_DATABASE_BACKEND == "mysql"
if KH_DEMO_MODE:
    if KH_DATABASE_BACKEND != "mysql":
        raise ValueError("Public demo mode requires a separate MySQL database.")
    KH_DATABASE = config("DEMO_DATABASE_URL", default="").strip()
    if not KH_DATABASE:
        raise ValueError("Configure a separate DEMO_DATABASE_URL for the public demo.")
    from sqlalchemy.engine import make_url

    normal_database = config("DATABASE_URL", default="").strip()
    normal_data = Path(config("KH_APP_DATA_DIR", default=str(this_dir / "ktem_app_data" / "platform"))).resolve()
    if (normal_database and make_url(KH_DATABASE).database == make_url(normal_database).database) or KH_APP_DATA_DIR == normal_data:
        raise ValueError("Public demo requires a separate MySQL schema and application data directory.")
else:
    KH_DATABASE = (
        config("DATABASE_URL", default="").strip()
        if KH_ENABLE_ALEMBIC else f"sqlite:///{KH_USER_DATA_DIR / 'sql.db'}"
    )
KH_FILESTORAGE_PATH = str(KH_USER_DATA_DIR / "files")
KH_WEB_SEARCH_BACKEND = (
    "kotaemon.indices.retrievers.tavily_web_search.WebSearch"
    # "kotaemon.indices.retrievers.jina_web_search.WebSearch"
)

KH_DOCSTORE = {
    # "__type__": "kotaemon.storages.ElasticsearchDocumentStore",
    # "__type__": "kotaemon.storages.SimpleFileDocumentStore",
    "__type__": config(
        "KH_DOCSTORE_TYPE",
        default=(
            "kotaemon.storages.docstores.mysql_fulltext.MySQLFullTextDocumentStore"
            if KH_ENABLE_ALEMBIC else
            "kotaemon.storages.docstores.sqlite_fts.SQLiteFTSDocumentStore"
            if os.name == "nt" else "kotaemon.storages.LanceDBDocumentStore"
        ),
    ),
    "path": str(KH_USER_DATA_DIR / "docstore"),
}
if KH_ENABLE_ALEMBIC:
    KH_DOCSTORE.pop("path")
    KH_DOCSTORE["parser"] = config("MYSQL_FULLTEXT_PARSER", default="standard")
KH_VECTORSTORE = {
    # "__type__": "kotaemon.storages.LanceDBVectorStore",
    "__type__": "kotaemon.storages.ChromaVectorStore",
    # "__type__": "kotaemon.storages.MilvusVectorStore",
    # "__type__": "kotaemon.storages.QdrantVectorStore",
    "path": str(KH_USER_DATA_DIR / "vectorstore"),
}
KH_LLMS = {}
KH_EMBEDDINGS = {}
KH_RERANKINGS = {}
KH_ENV_LLMS = {}
OPENAI_API_KEY = config("OPENAI_API_KEY", default="").strip()
IS_OPENAI_DEFAULT = bool(OPENAI_API_KEY and OPENAI_API_KEY != "<YOUR_OPENAI_KEY>")
OPENAI_API_BASE = config("OPENAI_API_BASE", default="") or "https://api.openai.com/v1"

if config("DEEPSEEK_API_KEY", default=""):
    KH_ENV_LLMS["deepseek"] = {
        "spec": {
            "__type__": "kotaemon.llms.chats.openai.DeepSeekChat",
            "base_url": config("DEEPSEEK_BASE_URL", default="https://api.deepseek.com"),
            "model": config("DEEPSEEK_MODEL", default="deepseek-flash"),
            "timeout": 90,
            "max_tokens": 2048,
        },
        "default": True,
    }

if IS_OPENAI_DEFAULT:
    KH_ENV_LLMS["openai"] = {
        "spec": {
            "__type__": "kotaemon.llms.chats.openai.EnvironmentChatOpenAI",
            "base_url": OPENAI_API_BASE,
            "model": config("OPENAI_CHAT_MODEL", default="gpt-4o-mini"),
            "timeout": 60,
        },
        "default": "deepseek" not in KH_ENV_LLMS,
    }

if config("LOCAL_CHAT_BASE_URL", default=""):
    KH_ENV_LLMS["local-chat"] = {
        "spec": {
            "__type__": "kotaemon.llms.ChatOpenAI",
            "base_url": config("LOCAL_CHAT_BASE_URL"),
            "model": config("LOCAL_CHAT_MODEL", default="qwen2.5-1.5b-instruct"),
            "api_key": "local",
            "temperature": 0,
            "max_tokens": 512,
            "timeout": 120,
        },
        "default": not KH_ENV_LLMS,
    }

# populate options from config
if config("AZURE_OPENAI_API_KEY", default="") and config(
    "AZURE_OPENAI_ENDPOINT", default=""
):
    if config("AZURE_OPENAI_CHAT_DEPLOYMENT", default=""):
        KH_LLMS["azure"] = {
            "spec": {
                "__type__": "kotaemon.llms.AzureChatOpenAI",
                "temperature": 0,
                "azure_endpoint": config("AZURE_OPENAI_ENDPOINT", default=""),
                "api_key": config("AZURE_OPENAI_API_KEY", default=""),
                "api_version": config("OPENAI_API_VERSION", default="")
                or "2024-02-15-preview",
                "azure_deployment": config("AZURE_OPENAI_CHAT_DEPLOYMENT", default=""),
                "timeout": 20,
            },
            "default": False,
        }
    if config("AZURE_OPENAI_EMBEDDINGS_DEPLOYMENT", default=""):
        KH_EMBEDDINGS["azure"] = {
            "spec": {
                "__type__": "kotaemon.embeddings.AzureOpenAIEmbeddings",
                "azure_endpoint": config("AZURE_OPENAI_ENDPOINT", default=""),
                "api_key": config("AZURE_OPENAI_API_KEY", default=""),
                "api_version": config("OPENAI_API_VERSION", default="")
                or "2024-02-15-preview",
                "azure_deployment": config(
                    "AZURE_OPENAI_EMBEDDINGS_DEPLOYMENT", default=""
                ),
                "timeout": 10,
            },
            "default": False,
        }

GOOGLE_API_KEY = config("GOOGLE_API_KEY", default="your-key")

if IS_OPENAI_DEFAULT:
    KH_EMBEDDINGS["openai"] = {
        "spec": {
            "__type__": "kotaemon.embeddings.OpenAIEmbeddings",
            "base_url": OPENAI_API_BASE,
            "api_key": "",
            "model": config(
                "OPENAI_EMBEDDINGS_MODEL", default="text-embedding-3-large"
            ),
            "timeout": 10,
            "context_length": 8191,
        },
        "default": IS_OPENAI_DEFAULT,
    }

VOYAGE_API_KEY = config("VOYAGE_API_KEY", default="")
if VOYAGE_API_KEY:
    KH_EMBEDDINGS["voyageai"] = {
        "spec": {
            "__type__": "kotaemon.embeddings.VoyageAIEmbeddings",
            "api_key": VOYAGE_API_KEY,
            "model": config("VOYAGE_EMBEDDINGS_MODEL", default="voyage-3-large"),
        },
        "default": False,
    }
    KH_RERANKINGS["voyageai"] = {
        "spec": {
            "__type__": "kotaemon.rerankings.VoyageAIReranking",
            "model_name": "rerank-2",
            "api_key": VOYAGE_API_KEY,
        },
        "default": False,
    }

if config("LOCAL_MODEL", default=""):
    KH_LLMS["ollama"] = {
        "spec": {
            "__type__": "kotaemon.llms.ChatOpenAI",
            "base_url": KH_OLLAMA_URL,
            "model": config("LOCAL_MODEL", default="qwen2.5:7b"),
            "api_key": "ollama",
        },
        "default": False,
    }
    KH_LLMS["ollama-long-context"] = {
        "spec": {
            "__type__": "kotaemon.llms.LCOllamaChat",
            "base_url": KH_OLLAMA_URL.replace("v1/", ""),
            "model": config("LOCAL_MODEL", default="qwen2.5:7b"),
            "num_ctx": 8192,
        },
        "default": False,
    }

    KH_EMBEDDINGS["ollama"] = {
        "spec": {
            "__type__": "kotaemon.embeddings.OpenAIEmbeddings",
            "base_url": KH_OLLAMA_URL,
            "model": config("LOCAL_MODEL_EMBEDDINGS", default="nomic-embed-text"),
            "api_key": "ollama",
        },
        "default": False,
    }
    KH_EMBEDDINGS["fast_embed"] = {
        "spec": {
            "__type__": "kotaemon.embeddings.FastEmbedEmbeddings",
            "model_name": "BAAI/bge-base-en-v1.5",
        },
        "default": False,
    }

# additional LLM configurations
KH_LLMS["claude"] = {
    "spec": {
        "__type__": "kotaemon.llms.chats.LCAnthropicChat",
        "model_name": "claude-3-5-sonnet-20240620",
        "api_key": "your-key",
    },
    "default": False,
}
KH_LLMS["google"] = {
    "spec": {
        "__type__": "kotaemon.llms.chats.LCGeminiChat",
        "model_name": "gemini-1.5-flash",
        "api_key": GOOGLE_API_KEY,
    },
    "default": not IS_OPENAI_DEFAULT,
}
KH_LLMS["groq"] = {
    "spec": {
        "__type__": "kotaemon.llms.ChatOpenAI",
        "base_url": "https://api.groq.com/openai/v1",
        "model": "llama-3.1-8b-instant",
        "api_key": "your-key",
    },
    "default": False,
}
KH_LLMS["cohere"] = {
    "spec": {
        "__type__": "kotaemon.llms.chats.LCCohereChat",
        "model_name": "command-r-plus-08-2024",
        "api_key": config("COHERE_API_KEY", default="your-key"),
    },
    "default": False,
}
KH_LLMS["mistral"] = {
    "spec": {
        "__type__": "kotaemon.llms.ChatOpenAI",
        "base_url": "https://api.mistral.ai/v1",
        "model": "ministral-8b-latest",
        "api_key": config("MISTRAL_API_KEY", default="your-key"),
    },
    "default": False,
}

# additional embeddings configurations
KH_EMBEDDINGS["cohere"] = {
    "spec": {
        "__type__": "kotaemon.embeddings.LCCohereEmbeddings",
        "model": "embed-multilingual-v3.0",
        "cohere_api_key": config("COHERE_API_KEY", default="your-key"),
        "user_agent": "default",
    },
    "default": False,
}
KH_EMBEDDINGS["google"] = {
    "spec": {
        "__type__": "kotaemon.embeddings.LCGoogleEmbeddings",
        "model": "models/text-embedding-004",
        "google_api_key": GOOGLE_API_KEY,
    },
    "default": False,
}
KH_EMBEDDINGS["mistral"] = {
    "spec": {
        "__type__": "kotaemon.embeddings.LCMistralEmbeddings",
        "model": "mistral-embed",
        "api_key": config("MISTRAL_API_KEY", default="your-key"),
    },
    "default": False,
}
# KH_EMBEDDINGS["huggingface"] = {
#     "spec": {
#         "__type__": "kotaemon.embeddings.LCHuggingFaceEmbeddings",
#         "model_name": "sentence-transformers/all-mpnet-base-v2",
#     },
#     "default": False,
# }

if config("KNOWLEDGEOPS_EMBEDDING_PROVIDER", default="fastembed") == "fastembed":
    for entry in KH_EMBEDDINGS.values():
        entry["default"] = False
    KH_EMBEDDINGS["fast_embed"] = {
        "spec": {
            "__type__": "kotaemon.embeddings.FastEmbedEmbeddings",
            "model_name": config("FASTEMBED_MODEL", default="BAAI/bge-base-en-v1.5"),
            "threads": config("KNOWLEDGEOPS_MODEL_THREADS", default=4, cast=int),
        },
        "default": True,
    }

# default reranking models
KH_RERANKINGS["cohere"] = {
    "spec": {
        "__type__": "kotaemon.rerankings.CohereReranking",
        "model_name": "rerank-v4.0-fast",
        "cohere_api_key": config("COHERE_API_KEY", default=""),
    },
    "default": bool(config("COHERE_API_KEY", default="")),
}
KH_RERANKINGS["local-cross-encoder"] = {
    "spec": {
        "__type__": "kotaemon.rerankings.fastembed.FastEmbedReranking",
        "model_name": config("RERANKER_MODEL", default="Xenova/ms-marco-MiniLM-L-6-v2"),
        "threads": config("KNOWLEDGEOPS_MODEL_THREADS", default=4, cast=int),
    },
    "default": not bool(config("COHERE_API_KEY", default="")),
}

KH_REASONINGS = [
    "ktem.reasoning.simple.FullQAPipeline",
]
KH_REASONINGS_USE_MULTIMODAL = config("USE_MULTIMODAL", default=False, cast=bool)
KH_VLM_ENDPOINT = "{0}/openai/deployments/{1}/chat/completions?api-version={2}".format(
    config("AZURE_OPENAI_ENDPOINT", default=""),
    config("OPENAI_VISION_DEPLOYMENT_NAME", default="gpt-4o"),
    config("OPENAI_API_VERSION", default=""),
)


SETTINGS_APP: dict[str, dict] = {}


SETTINGS_REASONING = {
    "use": {
        "name": "问答方式",
        "value": None,
        "choices": [],
        "component": "radio",
    },
    "lang": {
        "name": "回答语言",
        "value": "zh",
        "choices": [(lang, code) for code, lang in SUPPORTED_LANGUAGE_MAP.items()],
        "component": "dropdown",
    },
    "max_context_length": {
        "name": "模型上下文长度上限（Token）",
        "value": 6000,
        "component": "number",
    },
}

USE_GLOBAL_GRAPHRAG = config("USE_GLOBAL_GRAPHRAG", default=True, cast=bool)
USE_NANO_GRAPHRAG = config("USE_NANO_GRAPHRAG", default=False, cast=bool)
USE_LIGHTRAG = config("USE_LIGHTRAG", default=False, cast=bool)
USE_MS_GRAPHRAG = config("USE_MS_GRAPHRAG", default=False, cast=bool)

GRAPHRAG_INDEX_TYPES = []

if USE_MS_GRAPHRAG:
    GRAPHRAG_INDEX_TYPES.append("ktem.index.file.graph.GraphRAGIndex")
if USE_NANO_GRAPHRAG:
    GRAPHRAG_INDEX_TYPES.append("ktem.index.file.graph.NanoGraphRAGIndex")
if USE_LIGHTRAG:
    GRAPHRAG_INDEX_TYPES.append("ktem.index.file.graph.LightRAGIndex")

KH_INDEX_TYPES = [
    "ktem.index.file.FileIndex",
    *GRAPHRAG_INDEX_TYPES,
]

GRAPHRAG_INDICES = [
    {
        "name": graph_type.split(".")[-1].replace("Index", "")
        + " Collection",  # get last name
        "config": {
            "supported_file_types": (
                ".png, .jpeg, .jpg, .tiff, .tif, .pdf, .xls, .xlsx, .doc, .docx, "
                ".pptx, .csv, .html, .mhtml, .txt, .md, .zip"
            ),
            "private": True,
        },
        "index_type": graph_type,
    }
    for graph_type in GRAPHRAG_INDEX_TYPES
]

KH_INDICES = [
    {
        "name": "Financial Research Demo",
        "config": {
            "supported_file_types": (
                ".png, .jpeg, .jpg, .tiff, .tif, .pdf, .xls, .xlsx, .doc, .docx, "
                ".pptx, .csv, .html, .mhtml, .txt, .md, .zip"
            ),
            "private": True,
        },
        "index_type": "ktem.index.file.FileIndex",
    },
    *GRAPHRAG_INDICES,
]

FILE_INDEX_PIPELINE_SPLITTER_CHUNK_SIZE = 384
FILE_INDEX_PIPELINE_SPLITTER_CHUNK_OVERLAP = 64
FILE_INDEX_PIPELINE_FILE_EXTRACTORS = {
    ".pdf": "llama_index.readers.file.PDFReader",
    ".docx": "llama_index.readers.file.DocxReader",
}
