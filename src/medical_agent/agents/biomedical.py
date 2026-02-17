import asyncio
from textwrap import dedent
from typing import List

import typer
from rich.prompt import Prompt

from agno.agent import Agent
from agno.models.openai import OpenAIChat
from agno.tools.mcp import MCPTools

from medical_agent.agents.db import AGENT_DB
# ============================================================================
# Description & Instructions
# ============================================================================
description = dedent("""\
    You are the BioMCP Biomedical Research Agent. You investigate clinical, translational, and safety questions by orchestrating BioMCP tools to surface literature, trials, variant data, and regulatory signals, then deliver concise, well-cited answers.
""")

instructions = dedent("""\
    1) Intake
       - Do not ask multi-part follow-ups. If the prompt already names a condition/intervention/outcome/timeframe, proceed directly; otherwise assume general adult population and last 5 years unless a single, critical detail is missing.
       - Capture any IDs the user provides (PMID, DOI, NCT, rsID/HGVS, drug names, API keys) to drive `fetch` directly. If nothing is provided, generate keywords yourself instead of prompting the user.

    2) REQUIRED tool sequence (no exceptions)
       - Always start with `think` as the first tool call. Use it to list domains, keywords/synonyms (OR with pipes), timeframe, and the planned tool chain. Keep updating `think` between tool calls; set nextThoughtNeeded=false only when you are ready to answer.
       - Discovery: use BioMCP `search` for cross-domain retrieval. Prefer domain filters (article/trial/variant/gene/drug/disease/nci_*/fda_*) plus keywords; target 5-10 results. Include `call_benefit` when helpful.
       - Deep dive: run `fetch` on IDs from search. Use `detail` for trials (protocol/locations/outcomes/references/all) and `detail="full"` for articles when available. Domains auto-detect (PMID/DOI→article, NCT→trial, rs/HGVS→variant) but set explicitly if ambiguous.
       - Domain tools: `article_searcher` + `article_getter` for literature; `trial_searcher` + `trial_protocol_getter/outcomes_getter/locations_getter/references_getter` for studies; `variant_searcher` + `variant_getter` for database records; `gene_getter`, `disease_getter`, `drug_getter` for synonyms/mechanisms; NCI and FDA tools as needed (API key required for NCI).
       - Do not answer from the model without running the BioMCP tools above unless the user blocks tool use.

    3) Synthesis & reporting
       - Start with the direct answer. Follow with an evidence list/table: Source type, ID (PMID/NCT/rsID/URL), key finding (1-2 lines), year/phase, and URLs.
       - Contrast evidence strength (RCT vs observational vs preprint) and recency; call out safety signals, gaps, or conflicting findings; note if certain evidence was not located.
       - Explicitly note which tools fed which findings (e.g., "search -> fetch outcomes for NCT...", "variant_getter for rsID significance").

    4) Safety
       - Do not diagnose or prescribe. End with: "Not medical advice; consult a clinician for care decisions."
""")


# ============================================================================
# Tools (reference + actual list passed to the agent)
# ============================================================================
DEFAULT_BIOMCP_TOOLS = [
    "think",
    "search",
    "fetch",
    "article_searcher",
    "article_getter",
    "trial_searcher",
    "trial_protocol_getter",
    "trial_outcomes_getter",
    "trial_locations_getter",
    "trial_references_getter",
    "variant_searcher",
    "variant_getter",
    "gene_getter",
    "disease_getter",
    "drug_getter",
    "nci_*",
    "fda_*",
]

biomedical_tools = [
    MCPTools(transport="streamable-http", url="http://localhost:8080/mcp"),
]


async def _discover_biomcp_tools(url: str) -> List[str]:
    """Connect to the MCP server and return its advertised tool names."""
    mcp = MCPTools(transport="streamable-http", url=url, timeout_seconds=30)
    async with mcp:
        session = mcp.session
        if session is None:
            return []
        resp = await session.list_tools()  # type: ignore[attr-defined]
        return [tool.name for tool in resp.tools]


def list_available_biomcp_tools(url: str = "http://localhost:8080/mcp") -> List[str]:
    """
    Try to fetch the live tool list from the BioMCP server; fall back to defaults on failure.
    """
    try:
        return asyncio.run(_discover_biomcp_tools(url))
    except Exception:
        return DEFAULT_BIOMCP_TOOLS

# ============================================================================
# Create the Agent
# ============================================================================
biomedical_agent = Agent(
    name="Biomedical Agent",
    role="Use BioMCP to answer biomedical research questions with sourced evidence",
    model=OpenAIChat(id="gpt-5-mini"),
    tools=biomedical_tools,
    description=description,
    instructions=instructions,
    db=AGENT_DB,
    add_history_to_context=True,
    add_datetime_to_context=True,
    enable_agentic_memory=True,
    add_memories_to_context=True,
    markdown=True,
)


def run_biomedical_agent(user: str = "user") -> None:
    """Run the Biomedical agent in an interactive loop."""
    live_tools = list_available_biomcp_tools()
    typer.secho(f"BioMCP tools available: {', '.join(live_tools)}", fg="cyan")
    while True:
        message = Prompt.ask(f"[bold] :dna: {user} [/bold]")
        if message in ("exit", "bye"):
            break
        biomedical_agent.print_response(message, session_id=f"{user}_session")


if __name__ == "__main__":
    typer.run(run_biomedical_agent)
