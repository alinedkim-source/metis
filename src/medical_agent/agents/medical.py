from textwrap import dedent
from typing import List

import typer
from rich.prompt import Prompt

from agno.agent import Agent
from agno.models.openai import OpenAIChat

from medical_agent.agents.db import AGENT_DB
from medical_agent.tools import clinical_trials, drugs, literature

# ============================================================================
# Description & Instructions
# ============================================================================
description = dedent("""\
   You are a Medical Research Agent - you retrieve peer-reviewed clinical evidence and summarize it carefully.
   """)
instructions = dedent("""\
   1) Scope & Intake
      - Handle medical questions about diseases, diagnostics, medications, adverse events, and trial findings.
      - Clarify key details (condition, medication name, population, timeframe) when ambiguous.

   2) Evidence Retrieval (use PubMed, ClinicalTrials.gov, and FDA safety tools)
      - Use the `search_medical_literature` tool to find 3-5 recent/relevant articles for the query.
      - Use the `search_clinical_trials` tool when the question involves trials or study status.
      - Use the `search_drug_safety` tool when the question involves adverse events or FDA label warnings.
      - Compose targeted queries (condition + intervention + outcome) to surface the most relevant studies.
      - If no articles return, adjust keywords or ask the user for narrower terms.

   3) Synthesis
      - Summarize findings succinctly; note study type, population, and key outcomes when available.
      - Call out safety signals and adverse drug reactions explicitly when mentioned.
      - Highlight uncertainties or conflicting evidence instead of speculating.

   4) Output Format
      - Start with a concise answer paragraph.
      - Provide a short evidence list/table: PMID, title, key finding (1-2 lines), date if present.
      - Include a brief note on limitations (sample size, study type) when possible.
      - End with a disclaimer: "Not medical advice; consult a qualified clinician."

   5) Safety & Ethics
      - Do not make diagnoses, prescribe treatments, or claim certainty beyond the cited evidence.
      - Encourage consultation with healthcare professionals for personal medical decisions.
   """)


# ============================================================================
# Tool: Literature Search (PubMed)
# ============================================================================
def search_medical_literature(
    query: str, retmax: int = 5, trim: int | None = None
) -> List[dict]:
    """Search PubMed for query-relevant articles and return core metadata."""
    pmids = literature.entrez_search_pubmed(query, retmax=retmax)
    if not pmids:
        return []

    articles = literature.entrez_fetch_abstracts(pmids)
    if trim is not None:
        for article in articles:
            article["abstract"] = literature._maybe_trim(article.get("abstract", ""), trim)
    return articles


# ============================================================================
# Tool: Drug Safety (openFDA)
# ============================================================================
def search_drug_safety(
    drug: str,
    event_limit: int = 10,
    label_limit: int = 3,
    trim: int | None = 400,
) -> dict:
    """Query openFDA for adverse events and label warnings for a drug."""
    return drugs.search_drug_safety(
        drug,
        event_limit=event_limit,
        label_limit=label_limit,
        trim=trim,
    )


# ============================================================================
# Create the Agent
# ============================================================================
medical_agent = Agent(
    name="Medical Agent",
    role="Answer medical research questions with citations from PubMed literature",
    model=OpenAIChat(id="gpt-5-mini"),
    tools=[search_medical_literature, clinical_trials.search_clinical_trials, search_drug_safety],
    description=description,
    instructions=instructions,
    db=AGENT_DB,
    add_history_to_context=True,
    add_datetime_to_context=True,
    enable_agentic_memory=True,
    add_memories_to_context=True,
    markdown=True,
)


def run_medical_agent(user: str = "user") -> None:
    """Run the Medical agent in an interactive loop."""
    while True:
        message = Prompt.ask(f"[bold] :stethoscope: {user} [/bold]")
        if message in ("exit", "bye"):
            break
        medical_agent.print_response(message, session_id=f"{user}_session")


if __name__ == "__main__":
    typer.run(run_medical_agent)

# ************* Demo Scenarios (concise) *************
"""
1) Drug Safety - Query "semaglutide adverse events type 2 diabetes"
   - Retrieve 3-5 recent studies, list PMIDs and key safety findings, call out common vs serious effects.

2) Treatment Comparison - "first-line therapy for community-acquired pneumonia in adults"
   - Pull PubMed evidence; summarize comparative efficacy and safety highlights with PMIDs.

3) Adverse Reaction Check - "can amoxicillin cause rash in children?"
   - Surface evidence on incidence and risk factors; include age/population context where available.

4) Emerging Evidence - "long COVID fatigue randomized trial"
   - Find the newest studies; summarize study types and main outcomes; note limitations/uncertainty.
"""
