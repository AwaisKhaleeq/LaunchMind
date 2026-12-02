import time
import sys
from rich.console import Console
from rich.panel import Panel
from rich.live import Live
from rich.text import Text
from rich.spinner import Spinner
from rich.table import Table
from rich.box import ROUNDED

console = Console()

# web_runner.py sets this to receive every step as data: event_hook(kind, **data)
event_hook = None


def _emit(kind, **data):
    if event_hook:
        event_hook(kind, **data)


AGENT_COLORS = {
    "ceo": "bold cyan",
    "product": "bold magenta",
    "engineer": "bold green",
    "marketing": "bold yellow",
    "qa": "bold red",
    "system": "bold white"
}

def print_banner():
    """Prints the main LaunchMind banner."""
    console.print("\n")
    console.print(Panel(
        Text("🚀 LAUNCHMIND MAS: Autonomous AI Startup Team", justify="center", style="bold white on blue"),
        box=ROUNDED,
        padding=(1, 2)
    ))
    console.print("\n")

def print_step(agent, activity):
    """Prints a step with a spinner."""
    _emit("step", agent=agent, text=activity)
    color = AGENT_COLORS.get(agent.lower(), "white")
    console.print(f"[{color}]●[/{color}] [bold white]{agent.upper()}:[/bold white] {activity}...")

def print_message(from_agent, to_agent, msg_type, payload):
    """Prints a message in a beautiful panel."""
    _emit("message", sender=from_agent, to=to_agent, type=msg_type, payload=payload)
    from_color = AGENT_COLORS.get(from_agent.lower(), "white")
    to_color = AGENT_COLORS.get(to_agent.lower(), "white")
    
    header = Text()
    header.append(from_agent.upper(), style=from_color)
    header.append(" ➔ ", style="bold white")
    header.append(to_agent.upper(), style=to_color)
    header.append(f" [{msg_type.upper()}]", style="dim white")

    # Format payload nicely
    import json
    content = json.dumps(payload, indent=2)
    
    console.print("\n")
    console.print(Panel(
        content,
        title=header,
        title_align="left",
        border_style=from_color,
        box=ROUNDED,
        padding=(1, 2)
    ))

def print_agent_thought(agent, thought):
    """Prints an agent's internal reasoning/thought process."""
    _emit("thought", agent=agent, text=thought)
    color = AGENT_COLORS.get(agent.lower(), "white")
    console.print(f"\n[italic {color}]🗨️ {agent.upper()} Reasoning: {thought}[/italic {color}]")

def typing_print(text, style="white", speed=0.005):
    """Prints text with a typing effect."""
    for char in text:
        console.print(char, style=style, end="")
        sys.stdout.flush()
        time.sleep(speed)
    console.print()

def print_status_update(message, style="green"):
    """Prints a success or status update."""
    _emit("status", text=message)
    console.print(f"\n[bold {style}]✨ {message}[/bold {style}]")

def show_spinner(text, duration=2):
    """Shows a spinner for a certain duration."""
    with console.status(f"[bold yellow]{text}...", spinner="dots"):
        time.sleep(duration)

def print_preflight(results):
    """Prints the result of each connection check."""
    icons = {"ok": "✅", "failed": "❌", "skipped": "⏭️"}
    console.print("[bold]Connection check[/bold] (nothing is posted)")
    for name, (status, detail) in results.items():
        console.print(f"  {icons[status]} {name}: {detail}", markup=False)
    console.print()

def print_final_summary(results):
    """Prints what really happened in each step."""
    table = Table(title="🚀 Final Startup Launch Summary", box=ROUNDED, header_style="bold blue")
    table.add_column("Agent", style="cyan")
    table.add_column("Output / Result", style="white")

    engineer = results.get("engineer_result", {})
    qa = results.get("qa_result", {})
    delivery = results.get("delivery", {})
    icons = {"created": "✅", "sent": "✅", "failed": "❌", "skipped": "⏭️"}

    table.add_row("Product", Text("Value Prop: " + str(results.get("product_spec", {}).get("value_proposition", "N/A"))))
    for name, status in delivery.items():
        line = f"{icons.get(status, '❔')} {status}"
        url = {"GitHub PR": engineer.get("pr_url"), "GitHub issue": engineer.get("issue_url")}.get(name)
        table.add_row(name, Text(f"{line} {url}" if url else line))
    table.add_row("QA", f"Verdict: {str(qa.get('verdict', 'N/A')).upper()} | Ethics: {qa.get('ethics_score', 'N/A')}/10")
    for issue in qa.get("issues") or []:
        table.add_row("", Text(f"- {issue}"))

    console.print("\n")
    console.print(table)

    failed = [n for n, s in delivery.items() if s == "failed"]
    skipped = [n for n, s in delivery.items() if s == "skipped"]
    if failed:
        console.print(f"\n[bold red]❌ RUN FINISHED WITH FAILURES: {', '.join(failed)}[/bold red]")
    elif qa.get("verdict") != "pass":
        console.print("\n[bold yellow]⚠️ RUN FINISHED, BUT QA DID NOT PASS[/bold yellow]")
    elif skipped:
        console.print("\n[bold green]✅ RUN FINISHED[/bold green]")
    else:
        console.print("\n[bold green]✅ MISSION ACCOMPLISHED! Every step succeeded.[/bold green]")
    if skipped:
        console.print(f"[dim]Skipped: {', '.join(skipped)}[/dim]")
    console.print()
