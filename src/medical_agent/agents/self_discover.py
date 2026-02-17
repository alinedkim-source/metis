import asyncio
import json
from datetime import datetime
from pathlib import Path
from textwrap import dedent
from typing import Any, Dict, List
from uuid import uuid4

import typer
from rich.prompt import Prompt
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table

from agno.agent import Agent
from agno.models.openai import OpenAIChat
from agno.run.agent import RunContentEvent, RunOutput
from agno.workflow.step import Step
from agno.workflow.steps import Steps
from agno.workflow.types import StepInput, StepOutput

from agno.tools.mcp import MCPTools
from medical_agent.agents.db import AGENT_DB
from medical_agent.tools import clinical_trials, drugs, literature
from medical_agent.deep_research.llm import LLM
from medical_agent.deep_research.self_discover import SelfDiscover
from medical_agent.deep_research.reasoning.self_discover import (
    reasoning_modules as self_discover_reasoning_modules,
)

# ============================================================================
# Description & Instructions
# ============================================================================
description = dedent("""\
   You are a Self-Discover Medical Research Agent who plans before acting, then executes tool-driven steps to answer clinical evidence questions.
   """)
instructions = dedent("""\
   0) Self-Discover Planning (Select → Adapt → Implement)
      - Select: Restate the user goal, name 2-4 key subquestions that must be answered, and map each to the best tool (PubMed search or MCP resource).
      - Adapt: For each subquestion, craft precise queries (condition + intervention/exposure + outcome + population/timeframe when available).
      - Implement: Execute tools stepwise following the plan; after each call, record what was learned and whether to refine or proceed.

   1) Scope & Intake
      - Handle medical questions about diseases, diagnostics, medications, adverse events, and trial findings.
      - Clarify key details (condition, medication name, population, timeframe) when ambiguous.

   2) Evidence Retrieval (use PubMed, ClinicalTrials.gov, and FDA safety tools)
      - Use the `search_medical_literature` tool to find 3-5 recent/relevant articles for each subquestion.
      - Use the `search_clinical_trials` tool when trial evidence or study status is requested.
      - Use the `search_drug_safety` tool when adverse events or FDA label guidance is requested.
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
      - Include a compact "Plan → Actions → Findings" recap showing how Select/Adapt/Implement was executed.

   5) Safety & Ethics
      - Do not make diagnoses, prescribe treatments, or claim certainty beyond the cited evidence.
      - Encourage consultation with healthcare professionals for personal medical decisions.
   """)

execution_instructions = dedent("""\
   Execute a single planned step for the medical research request.
   - Focus only on the provided step goal; do not restate the overall plan or use Select/Adapt/Implement framing.
   - Use available tools (PubMed search via search_medical_literature or MCP) to gather concise findings for this step.
   - Return only this step's findings and any needed refinements for this step.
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
# Self-Discover Planning
# ============================================================================
console = Console()


async def _run_self_discover_planning(
    task: str, max_iterations: int = 3
) -> tuple[List[dict], List[Dict[str, Any]]]:
    """Run the self-discover planner and return the structure plus iteration trace."""
    self_discover = SelfDiscover(LLM())
    structure, iterations = await self_discover.plan_with_trace(
        task,
        reasoning_modules=self_discover_reasoning_modules,
        max_iterations=max_iterations,
    )
    return structure, iterations


def _render_reasoning_structure(structure: List[dict], *, title: str = "Self-Discover Plan") -> None:
    if not structure:
        console.print(Panel("No reasoning structure generated.", style="red"))
        return

    table = Table(
        title=title,
        title_style="bold cyan",
        header_style="bold white",
        show_lines=True,
    )
    table.add_column("Step", style="green", no_wrap=True)
    table.add_column("Description", style="white")

    for step in structure:
        table.add_row(str(step.get("step", "-")), str(step.get("content", "")))

    console.print(table)


def _render_iteration_details(iterations: List[Dict[str, Any]]) -> None:
    """Render Select → Adapt → Implement details for each self-discover loop."""
    if not iterations:
        console.print(Panel("No iteration trace generated.", style="yellow"))
        return

    for iteration in iterations:
        iteration_number = iteration.get("iteration", "-")
        console.rule(f"Iteration {iteration_number}")

        selected = iteration.get("selected_modules") or "No modules selected."
        console.print(Panel(selected, title="Select", title_align="left", style="cyan"))

        adapted = iteration.get("adapted_modules") or "No adaptations generated."
        console.print(Panel(adapted, title="Adapt", title_align="left", style="magenta"))

        implemented = iteration.get("implemented_structure") or []
        if implemented:
            _render_reasoning_structure(implemented, title="Implement")
        else:
            console.print(Panel("No implementation generated.", title="Implement", style="red"))

        feedback: Dict[str, Any] = iteration.get("feedback") or {}
        is_sufficient = feedback.get("is_sufficient", True)
        justification = feedback.get("justification") or "No justification provided."
        console.print(
            Panel(
                f"{'sufficient' if is_sufficient else 'needs refinement'}\n{justification}",
                title="Evaluation",
                style="green" if is_sufficient else "yellow",
            )
        )


def _build_step_executor(
    *,
    step_name: str,
    step_goal: str,
    user_message: str,
    session_id: str,
    user_id: str,
    step_tool_calls: List[Dict[str, Any]],
) -> Step:
    """Create a workflow Step that runs the agent for a specific plan step."""

    def _executor(step_input: StepInput) -> StepOutput:
        prior = step_input.get_all_previous_content()
        prompt = (
            f"You are executing plan step '{step_name}' for the user's request.\n"
            f"User request: {user_message}\n"
            f"Step goal: {step_goal}\n"
            f"Prior findings:\n{prior or 'None yet.'}\n\n"
            "Follow this step only. Use available tools (PubMed search via search_medical_literature or MCP) "
            "and return concise findings plus any refinement needed. Do not include Select/Adapt/Implement "
            "or other plan recaps in your output."
        )

        console.print(f"[bold cyan]▶ Running step {step_name}[/bold cyan] - {step_goal}")
        stream = self_discover_step_agent.run(
            input=prompt,
            session_id=session_id,
            user_id=user_id,
            stream=True,
            stream_events=True,
            yield_run_output=True,
        )

        streamed_content: List[str] = []
        tool_calls: List[Dict[str, Any]] = []
        final_response: RunOutput | None = None
        for event in stream:
            if isinstance(event, RunContentEvent):
                text = event.content or ""
                streamed_content.append(str(text))
                console.print(text, end="", highlight=False, soft_wrap=True)
                tool_calls.extend(_collect_tool_calls_from_event(event))
            elif isinstance(event, RunOutput):
                final_response = event
                tool_calls.extend(_collect_tool_calls_from_event(event))

        console.print(f"[bold green]✓ Completed step {step_name}[/bold green]")
        if final_response and final_response.tools:
            tool_calls.extend(_serialize_tool_calls(final_response.tools))
        deduped_tool_calls = _dedupe_tool_calls(tool_calls)
        _render_tool_calls(deduped_tool_calls, title=f"Tool Calls - Step {step_name}")
        step_tool_calls.append(
            {
                "step_name": step_name,
                "tool_calls": deduped_tool_calls,
            }
        )
        content = getattr(final_response, "content", None) or "".join(streamed_content)
        return StepOutput(step_name=step_name, content=content, success=True)

    return Step(name=step_name, description=step_goal, executor=_executor)


def _execute_plan_sequential(
    structure: List[dict],
    *,
    user_message: str,
    session_id: str,
    user_id: str,
) -> tuple[StepOutput, List[Dict[str, Any]]]:
    """Map the SelfDiscover plan to an agno sequential workflow and execute."""
    step_objects: List[Step] = []
    step_tool_calls: List[Dict[str, Any]] = []
    for step in structure:
        step_name = str(step.get("step", "Step"))
        step_goal = str(step.get("content", ""))
        step_objects.append(
            _build_step_executor(
                step_name=step_name,
                step_goal=step_goal,
                user_message=user_message,
                session_id=session_id,
                user_id=user_id,
                step_tool_calls=step_tool_calls,
            )
        )

    workflow = Steps(name="Self-Discover Execution", steps=step_objects)
    initial_input = StepInput(input=user_message)
    return (
        workflow.execute(initial_input, session_id=session_id, user_id=user_id),
        step_tool_calls,
    )


def _render_step_outputs(workflow_output: StepOutput) -> None:
    """Display sequential execution outputs in a compact table."""
    rows = []
    for step_output in workflow_output.steps or []:
        rows.append(
            (
                step_output.step_name or "-",
                str(step_output.content or "").strip(),
            )
        )

    if not rows:
        console.print(Panel("No step outputs to display.", style="yellow"))
        return

    table = Table(
        title="Step Execution Results",
        title_style="bold green",
        header_style="bold white",
        show_lines=True,
    )
    table.add_column("Step", style="green", no_wrap=True)
    table.add_column("Result", style="white")
    for name, result in rows:
        table.add_row(name, result)

    console.print(table)


def _render_tool_calls(tool_calls: List[Dict[str, Any]], *, title: str = "Tool Calls") -> None:
    """Render collected tool calls in a compact table."""
    if not tool_calls:
        return

    table = Table(
        title=title,
        title_style="bold cyan",
        header_style="bold white",
        show_lines=True,
    )
    table.add_column("Tool", style="green", no_wrap=True)
    table.add_column("Args", style="white")
    table.add_column("Result", style="white")
    table.add_column("Error", style="red", no_wrap=True)

    for tool_call in tool_calls:
        tool_name = str(tool_call.get("tool_name") or tool_call.get("tool") or "-")
        args = tool_call.get("tool_args")
        result = tool_call.get("result")
        error = tool_call.get("tool_call_error")
        try:
            args_text = json.dumps(args, ensure_ascii=True, sort_keys=True) if args else "-"
        except TypeError:
            args_text = str(args) if args is not None else "-"
        result_text = "-" if result in (None, "") else str(result)
        if len(result_text) > 160:
            result_text = f"{result_text[:157]}..."
        table.add_row(tool_name, args_text, result_text, "yes" if error else "no")

    console.print(table)


def _render_markdown(content: str) -> None:
    """Render markdown content using Rich."""
    if not content.strip():
        return
    console.print(Markdown(content))


def _render_final_synthesis(content: str) -> None:
    """Render the final synthesis in a boxed layout."""
    if not content.strip():
        console.print(Panel("No final response to display.", style="yellow"))
        return
    console.print(
        Panel(
            Markdown(content),
            title="Final synthesis",
            border_style="bold cyan",
            padding=(1, 2),
        )
    )


def _summarize_step_outputs(workflow_output: StepOutput) -> str:
    """Flatten step outputs into a text block for final synthesis."""
    lines: List[str] = []
    for step_output in workflow_output.steps or []:
        step_name = step_output.step_name or "Step"
        content = str(step_output.content or "").strip()
        lines.append(f"{step_name}: {content}")
    return "\n".join(lines)


def build_final_prompt(message: str, findings_summary: str) -> str:
    """Build the final synthesis prompt from the user request and step findings."""

    return (
        "You are the Final Synthesis module for a medical reasoning system. "
        "Use the step findings as your source of truth.\n\n"
        "Your goal: deliver a concise, user-aligned answer first, then (only if relevant) "
        "a clearly labeled deep-dive for expert-level context. Do NOT mention internal steps "
        "or planning.\n\n"
        "OUTPUT RULES:\n"
        "- No “Step” references or internal process details.\n"
        "- Answer must be correct, safe, and calibrated to uncertainty.\n"
        "- Separate “Core Answer” from “Deep-Dive” explicitly.\n"
        "- Keep the Core Answer concise (150–250 words).\n"
        "- Deep-Dive is optional and only if it adds meaningful clinical nuance.\n\n"
        "FORMAT (MANDATORY):\n"
        "1) Core Answer\n"
        "   - Bottom line (1–2 sentences)\n"
        "   - Key reasons (2–4 bullets)\n"
        "   - What depends on missing info (1–2 bullets, only if needed)\n"
        "   - Safety note (1 bullet if relevant)\n\n"
        "2) Deep-Dive (Optional)\n"
        "   - Only include if there are important edge cases, subgroup differences, or evidence gaps\n"
        "   - Use 3–6 bullets max\n"
        "   - Focus on decision-critical nuance, not research protocols or trial design\n"
        "   - No excessive lists, no clinician workflow checklists\n\n"
        "STYLE:\n"
        "- Plain language unless the user explicitly asks for clinical detail.\n"
        "- Avoid overgeneralization.\n"
        "- If evidence is limited, say so clearly and keep conclusions conditional.\n\n"
        f"User request: {message}\n\n"
        f"Step findings:\n{findings_summary}"
    )


def _serialize_tool_calls(tools: List[Any] | None) -> List[Dict[str, Any]]:
    """Normalize tool executions to JSON-friendly dicts."""
    if not tools:
        return []
    serialized: List[Dict[str, Any]] = []
    for tool in tools:
        if hasattr(tool, "to_dict"):
            serialized.append(tool.to_dict())
        elif isinstance(tool, dict):
            serialized.append(tool)
        else:
            serialized.append({"tool": str(tool)})
    return serialized


def _dedupe_tool_calls(tool_calls: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Deduplicate tool calls using stable identifiers when available."""
    seen: set[tuple[str | None, str | None, int | None, str]] = set()
    unique: List[Dict[str, Any]] = []
    for tool_call in tool_calls:
        args = tool_call.get("tool_args")
        if isinstance(args, (dict, list)):
            args_key = json.dumps(args, sort_keys=True, default=str)
        else:
            args_key = str(args)
        key = (
            tool_call.get("tool_call_id"),
            tool_call.get("tool_name"),
            tool_call.get("created_at"),
            args_key,
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(tool_call)
    return unique


def _collect_tool_calls_from_event(event: Any) -> List[Dict[str, Any]]:
    """Extract tool calls from streamed agent events."""
    tools = getattr(event, "tools", None)
    return _serialize_tool_calls(tools)


def _init_run_dir(run_id: str, timestamp: str, *, results_root: Path | None = None) -> Path:
    """Create a timestamped run directory for saving CLI outputs."""
    root = results_root or Path("results")
    run_dir = root / timestamp / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir


def _save_json(path: Path, payload: Dict[str, Any]) -> None:
    """Persist a JSON payload with repo-standard formatting."""
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _serialize_step_outputs(
    workflow_output: StepOutput,
    step_tool_calls: List[Dict[str, Any]] | None = None,
) -> List[Dict[str, Any]]:
    """Serialize workflow outputs for storage."""
    serialized: List[Dict[str, Any]] = []
    tool_calls_by_name: Dict[str, List[Dict[str, Any]]] = {}
    if step_tool_calls:
        for entry in step_tool_calls:
            name = str(entry.get("step_name") or "")
            if not name:
                continue
            tool_calls_by_name[name] = entry.get("tool_calls") or []

    for step_output in workflow_output.steps or []:
        step_name = step_output.step_name
        tool_calls = tool_calls_by_name.get(step_name or "", [])
        serialized.append(
            {
                "step_name": step_name,
                "content": step_output.content,
                "success": step_output.success,
                "tool_calls": tool_calls,
            }
        )
    return serialized


def _stream_agent_response(
    agent: Agent,
    prompt: str,
    *,
    session_id: str,
    user_id: str,
    stream_to_console: bool = True,
) -> tuple[str, List[Dict[str, Any]]]:
    """Stream an agent response to the console and return the full content."""
    stream = agent.run(
        input=prompt,
        session_id=session_id,
        user_id=user_id,
        stream=True,
        stream_events=True,
        yield_run_output=True,
    )

    streamed_content: List[str] = []
    tool_calls: List[Dict[str, Any]] = []
    final_response: RunOutput | None = None
    for event in stream:
        if isinstance(event, RunContentEvent):
            text = event.content or ""
            streamed_content.append(str(text))
            if stream_to_console:
                console.print(text, end="", highlight=False, soft_wrap=True)
            tool_calls.extend(_collect_tool_calls_from_event(event))
        elif isinstance(event, RunOutput):
            final_response = event
            tool_calls.extend(_collect_tool_calls_from_event(event))

    if final_response and final_response.tools:
        tool_calls.extend(_serialize_tool_calls(final_response.tools))

    return (
        getattr(final_response, "content", None) or "".join(streamed_content),
        _dedupe_tool_calls(tool_calls),
    )


# ============================================================================
# Create the Agent
# ============================================================================
self_discover_step_agent = Agent(
    name="Self-Discover Step Executor",
    role="Execute a single planned step for medical research synthesis without plan recaps",
    model=OpenAIChat(id="gpt-5-mini"),
    tools=[
        #MCPTools(transport="streamable-http", url="http://localhost:8080/mcp"),
        search_medical_literature,
        clinical_trials.search_clinical_trials,
        search_drug_safety,
    ],
    description="Step execution agent for self-discover workflow.",
    instructions=execution_instructions,
    db=AGENT_DB,
    add_history_to_context=True,
    add_datetime_to_context=True,
    enable_agentic_memory=True,
    add_memories_to_context=True,
    markdown=True,
)

self_discover_agent = Agent(
    name="Self-Discover Medical Agent",
    role="Plan (Select→Adapt→Implement) then answer medical research questions with citations from PubMed literature",
    model=OpenAIChat(id="gpt-5-mini"),
    tools=[
        #MCPTools(transport="streamable-http", url="http://localhost:8080/mcp"),
        search_medical_literature,
        clinical_trials.search_clinical_trials,
        search_drug_safety,
    ],
    description=description,
    instructions=instructions,
    db=AGENT_DB,
    add_history_to_context=True,
    add_datetime_to_context=True,
    enable_agentic_memory=True,
    add_memories_to_context=True,
    markdown=True,
)


def run_self_discover_agent(user: str = "user") -> None:
    """Run the Self-Discover medical agent in an interactive loop."""
    while True:
        message = Prompt.ask(f"[bold] :stethoscope: {user} [/bold]")
        if message in ("exit", "bye"):
            break

        timestamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
        run_id = uuid4().hex
        run_dir = _init_run_dir(run_id, timestamp)
        session_id = f"{user}_self_discover_session"

        console.print(Panel.fit("Running self-discover planner", style="cyan"))
        try:
            structure, iterations = asyncio.run(_run_self_discover_planning(message))
            _render_iteration_details(iterations)
            _render_reasoning_structure(structure)
            _save_json(
                run_dir / "planning_result.json",
                {
                    "timestamp": timestamp,
                    "run_id": run_id,
                    "user": user,
                    "session_id": session_id,
                    "request": message,
                    "structure": structure,
                    "iterations": iterations,
                },
            )
        except Exception as exc:  # pragma: no cover - defensive
            console.print(Panel(f"Planning failed: {exc}", style="red"))
            continue

        console.rule("Plan execution")
        try:
            workflow_output, step_tool_calls = _execute_plan_sequential(
                structure,
                user_message=message,
                session_id=session_id,
                user_id=user,
            )
            _render_step_outputs(workflow_output)
            _save_json(
                run_dir / "intermediate_result.json",
                {
                    "timestamp": timestamp,
                    "run_id": run_id,
                    "user": user,
                    "session_id": session_id,
                    "request": message,
                    "steps": _serialize_step_outputs(
                        workflow_output,
                        step_tool_calls=step_tool_calls,
                    ),
                    "step_tool_calls": step_tool_calls,
                },
            )
        except Exception as exc:  # pragma: no cover - defensive
            console.print(Panel(f"Plan execution failed: {exc}", style="red"))
            continue

        findings_summary = _summarize_step_outputs(workflow_output)
        final_prompt = build_final_prompt(message, findings_summary)

        final_response, final_tool_calls = _stream_agent_response(
            self_discover_agent,
            final_prompt,
            session_id=session_id,
            user_id=user,
            stream_to_console=False,
        )
        combined_tool_calls = _dedupe_tool_calls(
            [tc for entry in step_tool_calls for tc in entry.get("tool_calls", [])]
            + final_tool_calls
        )
        _render_tool_calls(combined_tool_calls, title="Tool Calls (All Steps + Final)")
        _render_final_synthesis(final_response)
        _save_json(
            run_dir / "final_result.json",
            {
                "timestamp": timestamp,
                "run_id": run_id,
                "user": user,
                "session_id": session_id,
                "request": message,
                "prompt": final_prompt,
                "response": final_response,
                "tool_calls": final_tool_calls,
                "all_tool_calls": combined_tool_calls,
            },
        )


if __name__ == "__main__":
    typer.run(run_self_discover_agent)

# ************* Demo Scenario (concise) *************
"""
Example: "semaglutide adverse events type 2 diabetes, what should I know?"
- Select: (1) common AEs, (2) serious AEs, (3) long-term safety signals; map to PubMed search.
- Adapt: build queries per subquestion (e.g., "semaglutide type 2 diabetes adverse events randomized").
- Implement: run searches, summarize PMIDs, synthesize findings, list limitations, provide disclaimer.
"""
