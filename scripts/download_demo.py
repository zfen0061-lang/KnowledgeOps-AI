"""Download the three public filings used by Financial Research Demo."""

from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import ZipFile


FILINGS = {
    "Apple-FY2024-10-K.pdf": (
        "https://wikirate-production-storage.fra1.cdn.digitaloceanspaces.com/files/22200770/51945629.pdf",
        "https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm",
    ),
    "Microsoft-FY2024-10-K.docx": (
        "https://cdn-dynmedia-1.microsoft.com/is/content/microsoftcorp/MSFT_FY24Q4_10K",
        "https://www.sec.gov/Archives/edgar/data/789019/000095017024087843/msft-20240630.htm",
    ),
    "NVIDIA-FY2025-annual-report.pdf": (
        "https://s201.q4cdn.com/141608511/files/doc_financials/2025/annual/NVIDIA-2025-Annual-Report.pdf",
        "https://www.sec.gov/Archives/edgar/data/1045810/000104581025000023/nvda-20250126.htm",
    ),
}


def download_demo(destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    for file_name, (download_url, official_url) in FILINGS.items():
        target = destination / file_name
        if target.exists():
            continue
        request = Request(
            download_url, headers={"User-Agent": "KnowledgeOps-AI-demo/1.0"}
        )
        with urlopen(request, timeout=90) as response:
            data = response.read()
        if target.suffix == ".pdf" and not data.startswith(b"%PDF-"):
            raise ValueError(f"Expected a PDF for {official_url}")
        if target.suffix == ".docx":
            from io import BytesIO

            with ZipFile(BytesIO(data)) as archive:
                archive.getinfo("word/document.xml")
        target.write_bytes(data)
        print(f"Downloaded {target.name} from {download_url}")


if __name__ == "__main__":
    download_demo(Path(__file__).resolve().parents[1] / "demo" / "downloads")
