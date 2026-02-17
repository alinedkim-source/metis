# Literature — PubMed/PMC & Entrez E-utilities

import argparse
import json
import os
from datetime import datetime

from Bio import Entrez

Entrez.email = "kimsfamily.ai@gmail.com"  # Required by NCBI!

BASE_EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"


def entrez_search_pubmed(term: str, retmax: int = 100):
    """Search PubMed for articles matching term; returns list of PMIDs."""
    # Entrez.read expects XML; using JSON here causes parsing errors.
    handle = Entrez.esearch(db="pubmed", term=term, retmax=retmax, retmode="xml")
    result = Entrez.read(handle)
    return result.get("IdList", [])


def entrez_fetch_abstracts(pmids: list[str]):
    """Retrieve full abstracts & citation info for list of PMIDs."""
    ids_str = ",".join(pmids)
    handle = Entrez.efetch(db="pubmed", id=ids_str, retmode="xml")
    records = Entrez.read(handle)
    articles = records.get("PubmedArticle", []) if isinstance(records, dict) else records

    parsed = []
    for article in articles:
        citation = article.get("MedlineCitation", {})
        article_meta = citation.get("Article", {})
        title = article_meta.get("ArticleTitle", "")
        abstract_field = article_meta.get("Abstract", {}).get("AbstractText", "")
        pmid = str(citation.get("PMID", ""))
        parsed.append(
            {
                "pmid": pmid,
                "title": title,
                "authors": _extract_authors(article_meta.get("AuthorList", [])),
                "abstract": _extract_abstract_text(abstract_field),
            }
        )
    return parsed


def entrez_fetch_xml(pmids: list[str]):
    """Retrieve full XML records for structured parsing."""
    ids_str = ",".join(pmids)
    handle = Entrez.efetch(db="pubmed", id=ids_str, retmode="xml")
    return Entrez.read(handle)


def _extract_authors(author_list) -> list[str]:
    """Normalize PubMed AuthorList to ['First Last', ...]."""
    if not author_list:
        return []
    names: list[str] = []
    for author in author_list:
        if not isinstance(author, dict):
            continue
        fore = author.get("ForeName") or author.get("Initials") or ""
        last = author.get("LastName") or ""
        full = f"{fore} {last}".strip()
        if full:
            names.append(full)
    return names


def _extract_abstract_text(abstract_field) -> str:
    """Normalize PubMed AbstractText field to readable string."""
    if not abstract_field:
        return ""
    if isinstance(abstract_field, str):
        return abstract_field

    parts: list[str] = []
    for item in abstract_field:
        if isinstance(item, dict):
            text = item.get("_", "")
            label = item.get("Label")
            parts.append(f"{label}: {text}" if label else text)
        else:
            parts.append(str(item))
    return "\n".join([p for p in parts if p])


def _maybe_trim(text: str, limit: int | None = None) -> str:
    """Trim long strings for CLI output."""
    if limit is None or len(text) <= limit:
        return text
    return text[:limit].rstrip() + "..."


def _save_results(query: str, articles: list[dict], results_dir: str = "results") -> str:
    """Persist search/abstract results to JSON for later use."""
    os.makedirs(results_dir, exist_ok=True)
    timestamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    safe_query = "".join(ch for ch in query if ch.isalnum() or ch in ("-", "_", " ")).strip()
    suffix = safe_query[:30].replace(" ", "_") or "query"
    filename = f"{timestamp}_{suffix}.json"
    path = os.path.join(results_dir, filename)
    payload = {
        "timestamp": timestamp,
        "query": query,
        "results": articles,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return path


def main():
    parser = argparse.ArgumentParser(
        description="Interactively search PubMed and fetch abstracts."
    )
    parser.add_argument(
        "--retmax", type=int, default=3, help="Max PMIDs to fetch per query."
    )
    parser.add_argument(
        "--email",
        default=None,
        help="Override Entrez email (NCBI requires one).",
    )
    parser.add_argument(
        "--trim",
        type=int,
        default=None,
        help="Trim abstract text to N characters (no trimming if omitted).",
    )
    args = parser.parse_args()

    if args.email:
        Entrez.email = args.email

    prompt = "search query (keywords or natural language; blank to exit)> "
    while True:
        query = input(prompt).strip()
        if not query:
            print("Exiting.")
            return

        print(f"\nSearching PubMed for '{query}' (retmax={args.retmax})...")
        try:
            pmids = entrez_search_pubmed(query, retmax=args.retmax)
        except Exception as exc:
            print(f"Search failed: {exc}\n")
            continue

        if not pmids:
            print("No PMIDs returned; try another query.\n")
            continue

        print(f"Found {len(pmids)} PMIDs: {', '.join(pmids)}")
        print("Fetching abstracts...\n")
        try:
            abstracts = entrez_fetch_abstracts(pmids)
        except Exception as exc:
            print(f"Abstract fetch failed: {exc}\n")
            continue

        if not abstracts:
            print("No abstracts returned.\n")
            continue

        for idx, article in enumerate(abstracts, 1):
            header = f"{idx}. PMID {article['pmid']} — {_maybe_trim(article['title'], 200)}"
            authors = ", ".join(article["authors"]) if article["authors"] else "[No authors listed]"
            abstract_text = article["abstract"] or "[No abstract provided]"
            if args.trim:
                abstract_text = _maybe_trim(abstract_text, args.trim)
            print(header)
            print(f"Authors: {authors}")
            print(abstract_text)
            print()

        saved_path = _save_results(query, abstracts)
        print(f"Saved results to {saved_path}\n")


if __name__ == "__main__":
    main()
