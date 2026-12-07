"""Single-run SEC synchronization suitable for a local scheduler."""

import time

from . import sec


def synchronize(workflow, owner, forms, per_form, import_filings, force=False):
    for company in workflow.store.companies(owner):
        started = int(time.time())
        status = workflow.store.sync_status(owner, company.cik)
        retry_after = status.get("retry_after")
        if not force and retry_after and started < retry_after:
            yield company.ticker, f"retry deferred until {retry_after} UTC epoch", False
            continue

        try:
            _, discovered = sec.discover(company.cik, per_form=per_form)
            filings = [filing for filing in discovered if filing.form in forms]
            rows = workflow.refresh_metrics(company.cik)
            imported = 0
            if import_filings:
                index_id = workflow.index.id
                complete = {
                    row["accession"]
                    for row in workflow.store.imports(owner, index_id, company.cik)
                    if row["status"] == "imported"
                }
                for filing in sorted(filings, key=lambda f: (f.filed, f.accession)):
                    if filing.accession not in complete:
                        workflow.import_filing(owner, filing)
                        imported += 1
                pending = {filing.accession for filing in filings} - {
                    row["accession"]
                    for row in workflow.store.imports(owner, index_id, company.cik)
                    if row["status"] == "imported"
                }
                if pending:
                    raise RuntimeError("Some SEC filings are still awaiting indexing.")
        except Exception as exc:
            # Keep the ledger readable and avoid serializing provider requests or credentials.
            kind = type(exc).__name__
            workflow.store.record_sync(owner, company.cik, int(time.time()), error=kind)
            yield company.ticker, f"sync failed ({kind})", True
            continue
        workflow.store.record_sync(owner, company.cik, int(time.time()))
        yield (
            company.ticker,
            f"{len(filings)} filings discovered, {imported} indexed, {len(rows)} metric-period rows",
            False,
        )
