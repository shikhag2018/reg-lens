"""Download official English PDFs of core EU banking legislation for the RAG corpus.

Source: EU Publications Office (Cellar), which serves the same authentic texts as EUR-Lex.
Each file is named by the act's official document date so the folder sorts chronologically:

    data/raw/eu_banking/<YYYY-MM-DD>_<SHORT-NAME>_<CELEX>.pdf

Each PDF is then sorted automatically (scripts/sort_pdfs.py) into with_images/
(formulas drawn as images, tables, scans) or without_images/ (text only, apart from the Official
Journal header emblem). Files already in either subfolder are reused and not moved.
A manifest.json in data/raw/eu_banking/ records each file's path, title,
CELEX, date and source URL for ingestion.

Usage:
    uv run python scripts/download_eu_regs.py            # skip files already downloaded
    uv run python scripts/download_eu_regs.py --force    # re-download everything
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from sort_pdfs import place_pdf  # scripts/sort_pdfs.py (same folder as this script)

OUT_DIR = Path(__file__).resolve().parents[1] / "data" / "raw" / "eu_banking"
SPARQL = "https://publications.europa.eu/webapi/rdf/sparql"
EURLEX = "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{celex}"
USER_AGENT = "reg-lens-corpus-fetcher/0.1"

# (CELEX, short name, category, description)
DOCUMENTS: list[tuple[str, str, str, str]] = [
    # --- Prudential requirements (Basel framework) ---
    ("32013R0575", "CRR", "prudential", "Capital Requirements Regulation"),
    ("32019R0876", "CRR2", "prudential", "CRR II amending Regulation"),
    ("32024R1623", "CRR3", "prudential", "CRR III (Basel III finalisation) amending Regulation"),
    ("32013L0036", "CRD4", "prudential", "Capital Requirements Directive IV"),
    ("32019L0878", "CRD5", "prudential", "CRD V amending Directive"),
    ("32024L1619", "CRD6", "prudential", "CRD VI amending Directive (third-country branches, ESG)"),
    ("32019R2033", "IFR", "prudential", "Investment Firms Regulation"),
    ("32019L2034", "IFD", "prudential", "Investment Firms Directive"),
    ("32002L0087", "FICOD", "prudential", "Financial Conglomerates Directive"),
    ("32019L2162", "CBD", "prudential", "Covered Bonds Directive"),
    ("32017R2402", "SECR", "prudential", "Securitisation Regulation"),
    ("31986L0635", "BAD", "prudential", "Bank Accounts Directive (annual accounts of banks)"),
    ("32019R0630", "CRR-NPL", "prudential", "CRR amendment: minimum loss coverage for NPEs"),
    ("32019R2160", "CRR-CB", "prudential", "CRR amendment: exposures in the form of covered bonds"),
    ("32020R0873", "CRR-QUICKFIX", "prudential", "CRR COVID-19 quick fix amending Regulation"),
    ("32022R2036", "CRR-DAISY", "prudential", "CRR amendment: resolution of G-SIIs (daisy chains)"),
    ("32021R0557", "SECR-AMD", "prudential", "Securitisation Regulation COVID amendment"),
    ("32001L0024", "WUD", "prudential", "Winding-up of credit institutions Directive"),
    ("32002L0047", "FCD", "prudential", "Financial Collateral Arrangements Directive"),
    # --- Supervision & Banking Union ---
    ("32010R1093", "EBA-REG", "supervision", "Regulation establishing the EBA"),
    ("32013R1024", "SSMR", "supervision", "Single Supervisory Mechanism Regulation"),
    ("32014R0468", "SSM-FR", "supervision", "SSM Framework Regulation (ECB/2014/17)"),
    ("32010R1092", "ESRB-REG", "supervision", "Regulation establishing the ESRB"),
    ("32019R2175", "ESA-REVIEW", "supervision", "ESAs review amending Regulation"),
    # --- Recovery, resolution & deposit guarantee ---
    ("32014L0059", "BRRD", "resolution", "Bank Recovery and Resolution Directive"),
    ("32019L0879", "BRRD2", "resolution", "BRRD II amending Directive"),
    ("32026L0806", "BRRD3-CMDI", "resolution", "CMDI reform amending BRRD"),
    ("32014R0806", "SRMR", "resolution", "Single Resolution Mechanism Regulation"),
    ("32019R0877", "SRMR2", "resolution", "SRMR II amending Regulation"),
    ("32026R0808", "SRMR3-CMDI", "resolution", "CMDI reform amending SRMR"),
    ("32014L0049", "DGSD", "resolution", "Deposit Guarantee Schemes Directive"),
    ("32026L0804", "DGSD2-CMDI", "resolution", "CMDI reform amending DGSD"),
    # --- Payments & e-money ---
    ("32015L2366", "PSD2", "payments", "Payment Services Directive 2"),
    ("32009L0110", "EMD2", "payments", "Electronic Money Directive 2"),
    ("32024R0886", "IPR", "payments", "Instant Payments Regulation"),
    ("32012R0260", "SEPA", "payments", "SEPA Regulation"),
    ("32021R1230", "CBPR", "payments", "Cross-border Payments Regulation"),
    ("32015R0751", "IFR-PAY", "payments", "Interchange Fee Regulation"),
    ("32014L0092", "PAD", "payments", "Payment Accounts Directive"),
    ("31998L0026", "SFD", "payments", "Settlement Finality Directive"),
    # --- AML / CFT ---
    ("32015L0849", "AMLD4", "aml", "4th Anti-Money Laundering Directive"),
    ("32018L0843", "AMLD5", "aml", "5th Anti-Money Laundering Directive"),
    ("32024R1624", "AMLR", "aml", "Anti-Money Laundering Regulation (single rulebook)"),
    ("32024L1640", "AMLD6", "aml", "6th Anti-Money Laundering Directive"),
    ("32024R1620", "AMLA-REG", "aml", "Regulation establishing the AML Authority (AMLA)"),
    ("32023R1113", "TFR", "aml", "Transfer of Funds Regulation (incl. crypto-assets)"),
    # --- Digital operational resilience & crypto ---
    ("32022R2554", "DORA", "digital", "Digital Operational Resilience Act"),
    ("32022L2556", "DORA-DIR", "digital", "DORA amending Directive"),
    ("32023R1114", "MiCA", "digital", "Markets in Crypto-Assets Regulation"),
    ("32016R0679", "GDPR", "digital", "General Data Protection Regulation"),
    ("32024R1689", "AI-ACT", "digital", "AI Act (credit scoring is high-risk)"),
    ("32022L2555", "NIS2", "digital", "NIS2 Directive on cybersecurity"),
    ("32024R1183", "EIDAS2", "digital", "European Digital Identity Framework (eIDAS 2) Regulation"),
    # --- Consumer credit & conduct ---
    ("32014L0017", "MCD", "consumer", "Mortgage Credit Directive"),
    ("32023L2225", "CCD2", "consumer", "Consumer Credit Directive (2023)"),
    ("32021L2167", "CSD-NPL", "consumer", "Credit Servicers and Credit Purchasers Directive"),
    ("32023L2673", "DMFSD", "consumer", "Distance contracts for financial services Directive"),
    ("32014R1286", "PRIIPS", "consumer", "PRIIPs key information documents Regulation"),
    # --- Markets & investment services (banks as investment firms / counterparties) ---
    ("32014L0065", "MIFID2", "markets", "Markets in Financial Instruments Directive II"),
    ("32014R0600", "MIFIR", "markets", "Markets in Financial Instruments Regulation"),
    ("32012R0648", "EMIR", "markets", "European Market Infrastructure Regulation"),
    ("32024R2987", "EMIR3", "markets", "EMIR 3 amending Regulation (active account)"),
    ("32024L2994", "EMIR3-DIR", "markets", "EMIR 3 amending Directive (CRD/IFD/UCITS)"),
    ("32015R2365", "SFTR", "markets", "Securities Financing Transactions Regulation"),
    ("32014R0596", "MAR", "markets", "Market Abuse Regulation"),
    ("32016R1011", "BMR", "markets", "Benchmarks Regulation"),
    ("32014R0909", "CSDR", "markets", "Central Securities Depositories Regulation"),
    # --- Accounting, audit & reporting ---
    ("32002R1606", "IAS-REG", "reporting", "IAS Regulation (IFRS adoption)"),
    ("32014R0537", "AUDIT-REG", "reporting", "Audit Regulation for public-interest entities"),
    ("32022L2464", "CSRD", "reporting", "Corporate Sustainability Reporting Directive"),
    ("32026L0470", "OMNIBUS-I", "reporting", "Omnibus I simplification of CSRD and CSDDD"),
    # --- Sustainable finance ---
    ("32019R2088", "SFDR", "sustainability", "Sustainable Finance Disclosure Regulation"),
    ("32020R0852", "TAXONOMY", "sustainability", "EU Taxonomy Regulation"),
    ("32023R2631", "EUGBS", "sustainability", "European Green Bonds Regulation"),
]


ENG = "http://publications.europa.eu/resource/authority/language/ENG"
# Preferred English PDF manifestation types, best first ("print" is the printed-OJ PDF).
PDF_TYPES = ("pdfa2a", "pdfa1a", "pdfa1b", "pdf1x", "pdfx", "pdf", "print")


def fetch_metadata(celexes: list[str]) -> dict[str, dict]:
    """For each CELEX, return its official document date and English PDF manifestation URL.

    Uses the Publications Office SPARQL endpoint (cdm:work_date_document is the act's date).
    """
    xsd = "http://www.w3.org/2001/XMLSchema#string"
    values = " ".join(f'"{c}"^^<{xsd}>' for c in celexes)
    query = f"""
        PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
        SELECT ?celex ?date ?m ?type ?title WHERE {{
          VALUES ?celex {{ {values} }}
          ?w cdm:resource_legal_id_celex ?celex ; cdm:work_date_document ?date .
          ?e cdm:expression_belongs_to_work ?w ;
             cdm:expression_uses_language <{ENG}> ;
             cdm:expression_title ?title .
          ?m cdm:manifestation_manifests_expression ?e ; cdm:manifestation_type ?type .
        }}"""
    url = SPARQL + "?" + urllib.parse.urlencode({"query": query})
    req = urllib.request.Request(
        url,
        headers={"Accept": "application/sparql-results+json", "User-Agent": USER_AGENT},
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        rows = json.load(resp)["results"]["bindings"]

    meta: dict[str, dict] = {}
    for r in rows:
        celex = r["celex"]["value"]
        entry = meta.setdefault(
            celex, {"date": r["date"]["value"], "title": r["title"]["value"], "pdfs": {}}
        )
        mtype = r["type"]["value"]
        if mtype in PDF_TYPES:
            entry["pdfs"][mtype] = r["m"]["value"]
    for entry in meta.values():
        ranked = [entry["pdfs"][t] for t in PDF_TYPES if t in entry["pdfs"]]
        entry["pdf_urls"] = ranked
    return meta


def download_pdf(manifestation_urls: list[str], dest: Path) -> int:
    """Download the first working English PDF manifestation. Returns bytes written."""
    last_err: Exception | None = None
    for m_url in manifestation_urls:
        req = urllib.request.Request(m_url + "/DOC_1", headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                body = resp.read()
        except urllib.error.URLError as e:
            last_err = e
            continue
        if not body.startswith(b"%PDF"):
            last_err = ValueError(f"{m_url}: response is not a PDF")
            continue
        dest.write_bytes(body)
        return len(body)
    raise RuntimeError(f"no English PDF available: {last_err}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="re-download existing files")
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    meta = fetch_metadata([d[0] for d in DOCUMENTS])

    manifest, failures = [], []
    for celex, short, category, description in DOCUMENTS:
        info = meta.get(celex)
        if not info or not info["pdf_urls"]:
            failures.append((celex, short, "no English PDF / date found in metadata"))
            continue
        date = info["date"]
        filename = f"{date}_{short}_{celex}.pdf"
        # Files may have been sorted into subfolders (with_images/, without_images/):
        # reuse an existing copy wherever it is; new downloads land in OUT_DIR itself.
        existing = next(OUT_DIR.rglob(filename), None)
        dest = existing or OUT_DIR / filename
        try:
            if existing and not args.force:
                status = "cached"
            else:
                download_pdf(info["pdf_urls"], dest)
                status = "downloaded"
                time.sleep(0.5)  # be polite to the server
            # New downloads land in OUT_DIR itself: move them into with_images/ or
            # without_images/ now, so manifest.json records the final path.
            dest = place_pdf(dest, OUT_DIR)
        except Exception as e:  # noqa: BLE001 - report and continue with the rest
            failures.append((celex, short, str(e)))
            continue
        print(f"[{status:>10}] {dest.parent.name}/{filename}  ({dest.stat().st_size / 1e6:.1f} MB)")
        manifest.append(
            {
                "filename": filename,
                "path": dest.relative_to(OUT_DIR).as_posix(),
                "title": description,
                "official_title": info["title"],
                "short_name": short,
                "celex": celex,
                "document_date": date,
                "category": category,
                "language": "en",
                "source_url": EURLEX.format(celex=celex),
            }
        )

    manifest.sort(key=lambda m: m["document_date"])
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"\n{len(manifest)} documents saved to {OUT_DIR}")
    for celex, short, err in failures:
        print(f"FAILED {short} ({celex}): {err}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
