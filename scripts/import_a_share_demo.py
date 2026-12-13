"""Load two pinned public A-share annual report summaries into a file index."""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx


DEMO = Path(__file__).resolve().parents[1] / "demo"
MANIFEST = DEMO / "a-share-filings.json"
DOWNLOAD_LIMIT = 10 * 1024 * 1024
CNINFO_ROOT = "https://static.cninfo.com.cn/finalpage/"


def filename(report):
    return (
        f"CN-{report['exchange']}-{report['stock_code']}-"
        f"{report['period_end']}-{report['announcement_id']}.pdf"
    )


def verify_pdf(path, expected_hash):
    if path.stat().st_size > DOWNLOAD_LIMIT:
        raise ValueError(f"PDF exceeds the pilot size limit: {path.name}")
    content = path.read_bytes()
    if (
        not content.startswith(b"%PDF-")
        or hashlib.sha256(content).hexdigest() != expected_hash
    ):
        raise ValueError(f"The PDF does not match the published snapshot: {path.name}")


def download_report(report, cache, client):
    source = report["source_url"]
    if not source.startswith(CNINFO_ROOT):
        raise ValueError("Expected a public CNINFO report URL.")
    target = cache / filename(report)
    if target.is_file():
        verify_pdf(target, report["sha256"])
        return target
    cache.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with client.stream("GET", source) as response:
            response.raise_for_status()
            with NamedTemporaryFile(
                dir=cache, suffix=".download", delete=False
            ) as output:
                temporary = Path(output.name)
                for block in response.iter_bytes():
                    if output.tell() + len(block) > DOWNLOAD_LIMIT:
                        raise ValueError("PDF download exceeds the pilot size limit.")
                    output.write(block)
        verify_pdf(temporary, report["sha256"])
        temporary.replace(target)
        return target
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def index_report(ingest, path, report):
    existing = ingest.route(path).get_id_if_exists(path)
    if existing:
        return existing, False
    metadata = {key: value for key, value in report.items() if key != "sha256"}
    metadata.update(
        {"market": "CN-A", "language": "zh", "source_sha256": report["sha256"]}
    )
    events = ingest.stream(path, source_metadata=metadata)
    while True:
        try:
            next(events)
        except StopIteration as finished:
            ids, errors, _ = finished.value
            if any(errors) or len(ids) != 1 or not ids[0]:
                raise RuntimeError(f"Indexing failed for {path.name}: {errors}")
            return ids[0], True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--download-only", action="store_true")
    mode.add_argument(
        "--collection", help="An existing file collection in your local workspace."
    )
    parser.add_argument("--cache", type=Path, default=DEMO / "downloads" / "a-share")
    args = parser.parse_args()
    reports = json.loads(MANIFEST.read_text(encoding="utf-8"))
    with httpx.Client(
        timeout=40, headers={"User-Agent": "KnowledgeOps-AI-filings-demo/1.0"}
    ) as client:
        paths = [download_report(report, args.cache, client) for report in reports]
    if args.download_only:
        for path in paths:
            print(path)
        return

    from theflow.settings import settings

    from ktem.main import App

    if settings.KH_ACCESS_MODE != "local":
        parser.error("Use an isolated local workspace for this demo importer.")
    app = App()
    app.make()
    index = next(
        (item for item in app.index_manager.indices if item.name == args.collection),
        None,
    )
    if index is None or not hasattr(index, "get_indexing_pipeline"):
        parser.error(
            f"Create the file collection {args.collection!r} in KnowledgeOps AI first."
        )
    options = app.default_settings.flatten()
    options[f"index.options.{index.id}.quick_index_mode"] = False
    ingest = index.get_indexing_pipeline(options, "default")
    for path, report in zip(paths, reports, strict=True):
        file_id, added = index_report(ingest, path, report)
        state = "indexed" if added else "already indexed"
        print(f"{report['stock_code']}: {state}, file ID {file_id}")


if __name__ == "__main__":
    main()
