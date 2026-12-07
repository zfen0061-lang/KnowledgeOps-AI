"""Refresh tracked SEC companies and import a bounded set of recent filings."""

import argparse
from datetime import datetime, timezone


def timestamp(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat() if value else "-"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--owner",
        required=True,
        help="Research owner ID; use default for the local demo",
    )
    parser.add_argument(
        "--forms", nargs="+", choices=["10-K", "10-Q", "8-K"], default=["10-K", "10-Q"]
    )
    parser.add_argument(
        "--per-form", type=int, default=8, choices=range(1, 51), metavar="1..50"
    )
    parser.add_argument(
        "--import-filings", action="store_true", help="Index newly discovered filings"
    )
    parser.add_argument(
        "--force", action="store_true", help="Retry now even during the backoff window"
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Show stored status without making requests",
    )
    args = parser.parse_args()

    if args.status:
        from ktem.research.store import ResearchStore

        store = ResearchStore()
        for company in store.companies(args.owner):
            status = store.sync_status(args.owner, company.cik)
            print(
                f"{company.ticker}: last attempt {timestamp(status.get('last_attempt'))}, "
                f"last success {timestamp(status.get('last_success'))}, "
                f"retry after {timestamp(status.get('retry_after'))}, "
                f"failures {status.get('failures', 0)}, error {status.get('error') or '-'}"
            )
        return 0

    from ktem.main import App
    from ktem.research.sync import synchronize
    from ktem.research.workflow import ResearchWorkflow

    workflow = ResearchWorkflow(App())
    failed = False
    for ticker, message, error in synchronize(
        workflow,
        args.owner,
        args.forms,
        args.per_form,
        args.import_filings,
        args.force,
    ):
        print(f"{ticker}: {message}", flush=True)
        failed |= error
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
