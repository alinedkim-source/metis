import asyncio
import logging
from typing import Any, Dict, List, Mapping, Optional, Tuple

import typer
from rich.console import Console
from rich.logging import RichHandler
from rich.panel import Panel
from rich.table import Table

from medical_agent.deep_research.llm import LLM
from medical_agent.deep_research.reasoning import reasoning_modules
from medical_agent.deep_research.self_discover import SelfDiscover

app = typer.Typer(
    add_completion=False,
    help="Generate a reasoning plan with the self-discover workflow.",
)
console = Console()


def _configure_logging(verbose: bool) -> None:
    """Configure logging with Rich for cleaner CLI output."""
    handler = RichHandler(
        console=console,
        show_time=False,
        show_path=False,
        markup=True,
        rich_tracebacks=True,
    )
    logging.basicConfig(
        level=logging.INFO if verbose else logging.WARNING,
        format="%(message)s",
        handlers=[handler],
        force=True,
    )
    for noisy_logger in ("httpx", "openai", "httpcore"):
        logging.getLogger(noisy_logger).setLevel(
            logging.INFO if verbose else logging.WARNING
        )


async def run_self_discover(task: str, max_iterations: int = 3) -> Tuple[List[Mapping[str, str]], List[Dict[str, Any]]]:
    """Run the SelfDiscover workflow and return the resulting structure and trace."""
    llm = LLM()
    self_discover = SelfDiscover(llm)

    structure, iterations = await self_discover.plan_with_trace(
        task,
        reasoning_modules=list(reasoning_modules),
        max_iterations=max_iterations,
    )
    return structure, iterations


def _render_structure(structure: List[Mapping[str, str]], *, title: str = "Final Reasoning Structure") -> None:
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
    """Render the select -> adapt -> implement steps for each iteration."""
    if not iterations:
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
            _render_structure(implemented, title="Implement")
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


@app.command("plan")
def cli(
    task: Optional[str] = typer.Option(
        None,
        "--task",
        "-t",
        help="Task to reason about. Will prompt if omitted.",
    ),
    max_iterations: int = typer.Option(
        3,
        "--max-iterations",
        "-m",
        min=1,
        help="Maximum self-discover iterations to run.",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help="Show verbose logs from the reasoning process.",
    ),
) -> None:
    """Run the self-discover workflow and display a formatted plan."""
    _configure_logging(verbose)

    if not task:
        task = typer.prompt("Enter your reasoning task").strip()

    if not task:
        typer.secho("A reasoning task is required to continue.", fg="red")
        raise typer.Exit(code=1)

    console.print(Panel.fit(f"🧭 Self-discover planner\n[bold]Task:[/bold] {task}", style="cyan"))
    console.print(f"[bold]Max iterations:[/bold] {max_iterations}")

    with console.status("Thinking through reasoning modules...", spinner="dots"):
        structure, iterations = asyncio.run(run_self_discover(task, max_iterations))

    if not structure:
        console.print(Panel("No reasoning structure could be generated.", style="red"))
        raise typer.Exit(code=1)

    _render_iteration_details(iterations)
    _render_structure(structure)
    typer.secho(f"{len(structure)} step(s) generated.", fg="green", bold=True)


if __name__ == "__main__":
    app()
