# BioMCP Tool Tutorial

Complete, python-first guide to the biomedical MCP tools (merged from `mcp_tools_tutorial.md`). Use this to pick the right tool, see the payload, and drop a runnable `MCPTools` snippet into an agent.

## Quickstart (agno `MCPTools`)
- Configure your MCP server in `src/medical_agent/tools/mcp.json` (or point the `url` at a running server).
- Run the complete example below to connect, reason with `think`, search, and fetch details. Every later example assumes this `session` object.

```python
import asyncio
from agno.tools.mcp import MCPTools


async def main() -> None:
    mcp = MCPTools(
        transport="streamable-http",
        url="http://localhost:8080/mcp",
        timeout_seconds=30,
    )
    await mcp.connect()
    session = mcp.session
    if session is None:
        raise RuntimeError("No MCP session")

    # Mandatory reasoning step before searching
    await session.call_tool(
        "think",
        {
            "thought": "Outline variant research steps",
            "thoughtNumber": 1,
            "totalThoughts": 3,
            "nextThoughtNeeded": True,
        },
    )

    hits = await session.call_tool(
        "search",
        {"query": "gene:BRAF AND disease:melanoma AND trials.phase:3", "max_results_per_domain": 10},
    )
    trial = await session.call_tool("fetch", {"id": "NCT04280705", "detail": "all"})
    print("Search hits:", hits)
    print("Trial:", trial)

    await mcp.close()


if __name__ == "__main__":
    asyncio.run(main())
```

## Workflow Ground Rules
- Always run `think` first for biomedical analysis to lay out the plan, then call `search`/`fetch` or domain tools.
- Prefer domain-specific tools (articles, trials, variants, NCI, OpenFDA) for focused queries; use `search`/`fetch` for unified access.
- Pagination: most tools accept `page` and `page_size` or `limit`/`page`.
- API keys: NCI and some OpenFDA endpoints accept optional keys; pass them when available to avoid throttling.

## Core Orchestration

### think
- Purpose: mandatory structured reasoning step before biomedical searches or cross-tool synthesis.
- Required: `thought`, `thoughtNumber`, `totalThoughts`; optional `nextThoughtNeeded`.
- Example:
```python
await session.call_tool(
    "think",
    {"thought": "Plan melanoma BRAF resistance review", "thoughtNumber": 1, "totalThoughts": 4, "nextThoughtNeeded": True},
)
```

### search
- Purpose: unified cross-domain search (articles, trials, variants, genes, drugs, diseases, NCI, FDA) with fielded query language.
- Required: `query`; optional domain filters and facets like `genes`, `diseases`, `variants`, `phase`, `recruiting_status`, `max_results_per_domain`.
- Example:
```python
hits = await session.call_tool(
    "search",
    {"query": "gene:BRAF AND disease:melanoma AND trials.phase:3", "max_results_per_domain": 20},
)
```

### fetch
- Purpose: fetch a single record by ID (PMID/DOI, NCT, HGVS/rsid, gene/drug/disease IDs, NCI IDs, FDA IDs).
- Required: `id`; optional `domain` (auto-detected), `detail` (e.g., trial sections), `api_key`.
- Example:
```python
trial = await session.call_tool("fetch", {"id": "NCT04280705", "detail": "all"})
```

## Literature Tools

### article_searcher
- Purpose: find biomedical articles and preprints by genes, variants, diseases, chemicals, and keywords.
- Inputs: filters for `genes`, `variants`, `diseases`, `chemicals`, `keywords`; toggles `include_preprints`, `include_cbioportal`; paging.
- Example:
```python
await session.call_tool(
    "article_searcher",
    {"genes": ["ERBB2"], "variants": ["p.D277Y"], "page_size": 20},
)
```

### article_getter
- Purpose: retrieve full metadata/text for a PubMed article by PMID.
- Required: `pmid`.
- Example:
```python
paper = await session.call_tool("article_getter", {"pmid": "35271234"})
```

## Clinical Trials Tools

### trial_searcher
- Purpose: find ClinicalTrials.gov studies by condition, intervention, phase, recruiting status, or location.
- Inputs: `conditions`, `interventions`, `other_terms`, `recruiting_status`, `phase`, `location` or `lat`/`long` with `distance`, demographics (`age_group`, `sex`, `healthy_volunteers`), `study_type`, `funder_type`.
- Example:
```python
await session.call_tool(
    "trial_searcher",
    {"conditions": ["melanoma"], "phase": "3", "recruiting_status": "Recruiting", "page_size": 20},
)
```

### trial_getter
- Purpose: core trial metadata by NCT ID.
- Required: `nct_id`.
- Example:
```python
await session.call_tool("trial_getter", {"nct_id": "NCT04280705"})
```

### trial_protocol_getter
- Purpose: protocol/eligibility details for a trial.
- Required: `nct_id`.
- Example:
```python
await session.call_tool("trial_protocol_getter", {"nct_id": "NCT04280705"})
```

### trial_references_getter
- Purpose: publications and references linked to a trial.
- Required: `nct_id`.
- Example:
```python
await session.call_tool("trial_references_getter", {"nct_id": "NCT04280705"})
```

### trial_outcomes_getter
- Purpose: primary and secondary outcomes for a trial.
- Required: `nct_id`.
- Example:
```python
await session.call_tool("trial_outcomes_getter", {"nct_id": "NCT04280705"})
```

### trial_locations_getter
- Purpose: study sites and contacts for a trial.
- Required: `nct_id`.
- Example:
```python
await session.call_tool("trial_locations_getter", {"nct_id": "NCT04280705"})
```

## Variant and Molecular Tools

### variant_searcher
- Purpose: search variant databases by gene, HGVS/cDNA/protein notations, rsID, region, significance, frequency, and functional scores.
- Inputs: `gene`, `hgvs`, `hgvsp`, `hgvsc`, `rsid`, `region`, `significance`, frequency range, `consequence`, `cadd_score_min`, `sift_prediction`, `polyphen_prediction`, `include_cbioportal`, `include_oncokb`.
- Example:
```python
await session.call_tool("variant_searcher", {"gene": "BRAF", "significance": "pathogenic", "page_size": 25})
```

### variant_getter
- Purpose: fetch full details for one variant record.
- Required: `variant_id` (HGVS or rsID); optional `include_external` to pull linked sources.
- Example:
```python
await session.call_tool("variant_getter", {"variant_id": "chr7:g.140453136A>T", "include_external": True})
```

### alphagenome_predictor
- Purpose: predict regulatory impact of variants with AlphaGenome (expression, chromatin, splicing, promoter activity).
- Required: `chromosome`, `position`, `reference`, `alternate`; optional `interval_size`, `tissue_types`, `significance_threshold`, `api_key`.
- Example:
```python
await session.call_tool(
    "alphagenome_predictor",
    {"chromosome": "7", "position": 140453136, "reference": "A", "alternate": "T", "tissue_types": ["blood"]},
)
```

### gene_getter
- Purpose: gene lookup (symbol or ID) via MyGene.info.
- Required: `gene_id_or_symbol`.
- Example:
```python
await session.call_tool("gene_getter", {"gene_id_or_symbol": "BRAF"})
```

### disease_getter
- Purpose: disease lookup via MyDisease.info.
- Required: `disease_id_or_name`.
- Example:
```python
await session.call_tool("disease_getter", {"disease_id_or_name": "melanoma"})
```

### drug_getter
- Purpose: drug/chemical lookup via MyChem.info.
- Required: `drug_id_or_name`.
- Example:
```python
await session.call_tool("drug_getter", {"drug_id_or_name": "imatinib"})
```

## NCI Knowledgebase Tools

### nci_organization_searcher
- Purpose: search NCI cancer centers/sponsors by name, type, or location.
- Inputs: `name`, `organization_type`, `city`, `state`, optional `api_key`.
- Example:
```python
await session.call_tool(
    "nci_organization_searcher",
    {"name": "memorial", "state": "NY", "page_size": 20},
)
```

### nci_organization_getter
- Purpose: fetch one NCI organization record.
- Required: `organization_id`; optional `api_key`.
- Example:
```python
await session.call_tool("nci_organization_getter", {"organization_id": "NCI-2011-03337"})
```

### nci_intervention_searcher
- Purpose: search NCI interventions (drugs/devices/procedures).
- Inputs: `name`, `intervention_type`, `synonyms`, optional `api_key`.
- Example:
```python
await session.call_tool(
    "nci_intervention_searcher",
    {"name": "pembrolizumab", "intervention_type": "Drug"},
)
```

### nci_intervention_getter
- Purpose: fetch one NCI intervention record.
- Required: `intervention_id`; optional `api_key`.
- Example:
```python
await session.call_tool("nci_intervention_getter", {"intervention_id": "INT123456"})
```

### nci_biomarker_searcher
- Purpose: search NCI biomarkers used in trial eligibility.
- Inputs: `name`, `biomarker_type`, optional `api_key`.
- Example:
```python
await session.call_tool("nci_biomarker_searcher", {"name": "PD-L1"})
```

### nci_disease_searcher
- Purpose: search NCI disease terminology.
- Inputs: `name`, optional `include_synonyms`, `category`, `api_key`.
- Example:
```python
await session.call_tool(
    "nci_disease_searcher",
    {"name": "breast carcinoma", "include_synonyms": True},
)
```

## FDA Safety and Labeling Tools

### openfda_adverse_searcher
- Purpose: search FAERS adverse event reports by drug and reaction; includes seriousness flags.
- Inputs: `drug`, `reaction`, optional `serious`, paging, optional `api_key`.
- Example:
```python
await session.call_tool(
    "openfda_adverse_searcher",
    {"drug": "pembrolizumab", "reaction": "pneumonitis", "serious": True, "limit": 50},
)
```

### openfda_adverse_getter
- Purpose: detailed FAERS report by ID.
- Required: `report_id`; optional `api_key`.
- Example:
```python
await session.call_tool("openfda_adverse_getter", {"report_id": "12345678"})
```

### openfda_label_searcher
- Purpose: search FDA drug labels for indications, boxed warnings, or section text.
- Inputs: `name`, `indication`, `boxed_warning`, `section`, paging, optional `api_key`.
- Example:
```python
await session.call_tool("openfda_label_searcher", {"name": "imatinib", "section": "warnings"})
```

### openfda_label_getter
- Purpose: full label text by set ID, with optional section filtering.
- Required: `set_id`; optional `sections`, `api_key`.
- Example:
```python
await session.call_tool(
    "openfda_label_getter",
    {"set_id": "c9b04a5c-7f0e-49c0-b5c1-2af7e3dfd4c2", "sections": ["indications_and_usage"]},
)
```

### openfda_device_searcher
- Purpose: search MAUDE medical device adverse event reports; genomic/diagnostic devices by default.
- Inputs: `device`, `manufacturer`, `problem`, `product_code`, `genomics_only` toggle, paging, optional `api_key`.
- Example:
```python
await session.call_tool(
    "openfda_device_searcher",
    {"device": "sequencer", "problem": "overheating", "genomics_only": False, "limit": 25},
)
```

### openfda_device_getter
- Purpose: detailed device event report by MDR key.
- Required: `mdr_report_key`; optional `api_key`.
- Example:
```python
await session.call_tool("openfda_device_getter", {"mdr_report_key": "9876543"})
```

### openfda_approval_searcher
- Purpose: search Drugs@FDA approval records by drug name, application number, or approval year.
- Inputs: `drug`, `application_number`, `approval_year`, paging, optional `api_key`.
- Example:
```python
await session.call_tool("openfda_approval_searcher", {"drug": "imatinib", "approval_year": "2001"})
```

### openfda_approval_getter
- Purpose: detailed approval dossier for one application.
- Required: `application_number`; optional `api_key`.
- Example:
```python
await session.call_tool("openfda_approval_getter", {"application_number": "NDA021588"})
```

### openfda_recall_searcher
- Purpose: search drug recalls by product, class (I/II/III), status, reason, or date.
- Inputs: `drug`, `recall_class`, `status`, `reason`, `since_date`, paging, optional `api_key`.
- Example:
```python
await session.call_tool(
    "openfda_recall_searcher",
    {"drug": "metformin", "recall_class": "2", "status": "ongoing"},
)
```

### openfda_recall_getter
- Purpose: full recall details for one recall number.
- Required: `recall_number`; optional `api_key`.
- Example:
```python
await session.call_tool("openfda_recall_getter", {"recall_number": "D-123-2024"})
```

### openfda_shortage_searcher
- Purpose: search FDA drug shortage records by product, status, or therapeutic category.
- Inputs: `drug`, `status`, `therapeutic_category`, paging, optional `api_key`.
- Example:
```python
await session.call_tool("openfda_shortage_searcher", {"drug": "cisplatin", "status": "current", "limit": 50})
```

### openfda_shortage_getter
- Purpose: detailed shortage timeline and reasons for a specific drug.
- Required: `drug`; optional `api_key`.
- Example:
```python
await session.call_tool("openfda_shortage_getter", {"drug": "cisplatin"})
```

## Patterns and Pitfalls
- Start with `think` to anchor the research steps and set `nextThoughtNeeded` when more analysis is required.
- Choose the right domain: `article` for literature, `variant` for database facts, `trial` for clinical studies, `nci_*` and `openfda_*` for registries/safety.
- In search tools, multi-value lists are ANDed; use `|` inside strings for OR (e.g., `keywords="R173|Arg173|p.R173"`).
- Provide `api_key` for NCI/OpenFDA when available; include both `city` and `state` for NCI organization lookups.
- Pass precise identifiers when moving from search to fetch (PMID, DOI, NCT ID, rsID/HGVS, DrugBank ID, MONDO/DOID).
