# Public SEC demonstration corpus

The historical evaluation uses three original reports. `python scripts/download_demo.py` downloads the files to the ignored `demo/downloads` directory.

| Local file | Official EDGAR filing |
|---|---|
| Apple-FY2024-10-K.pdf | [Apple FY2024 Form 10-K](https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm) |
| Microsoft-FY2024-10-K.docx | [Microsoft FY2024 Form 10-K](https://www.sec.gov/Archives/edgar/data/789019/000095017024087843/msft-20240630.htm) |
| NVIDIA-FY2025-annual-report.pdf | [NVIDIA FY2025 Form 10-K](https://www.sec.gov/Archives/edgar/data/1045810/000104581025000023/nvda-20250126.htm) |

The download script uses available issuer or archival copies. NVIDIA's PDF includes the Form 10-K inside the annual report. The live research acceptance runs separately from this fixed corpus, using NVIDIA's SEC Submissions and Company Facts endpoints and selected native EDGAR HTML filings.

The Phase 2 evaluation adds the [two pinned NVIDIA EDGAR HTML filings](phase2-filings.json). It uses `questions.json` as the tuning split and `questions-heldout.json` as the held-out split. In the held-out file each row gives the ID, category, question, expected file-name prefix, expected values and required citation phrases. Numeric values are in millions where the question asks for that unit. See [Quickstart](../docs/QUICKSTART.md) for the benchmark command and offline replay.
