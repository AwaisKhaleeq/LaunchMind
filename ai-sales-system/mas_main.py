import sys
import os

# Fix for Windows terminal emojis
if sys.stdout.encoding != 'utf-8':
    try:
        import io
        sys.stdout = io.TextIOWrapper(sys.stdout.detach(), encoding='utf-8', errors='replace')
        sys.stderr = io.TextIOWrapper(sys.stderr.detach(), encoding='utf-8', errors='replace')
    except Exception:
        pass

from dotenv import load_dotenv

# --demo: offline run. Must happen before the agents are imported, because they
# read these at import time. load_dotenv() never overrides variables already set,
# so blanking them here keeps the real .env credentials unused.
if "--demo" in sys.argv:
    os.environ["USE_MOCK_AI"] = "1"
    for _var in ("GITHUB_TOKEN", "SLACK_BOT_TOKEN", "GMAIL_APP_PASSWORD"):
        os.environ[_var] = ""

from agents.message_bus import init_message_bus
from agents.ceo_agent import CEOAgent
from agents.ui_utils import print_banner, print_final_summary, print_preflight, console, show_spinner

# Load environment variables here (GITHUB_TOKEN, SLACK_BOT_TOKEN)
load_dotenv()

def main():
    print_banner()

    # Initialize the SQLite message bus database
    init_message_bus()

    from rich.prompt import Confirm, Prompt

    # Live runs: check the keys before spending AI credit or posting anything
    if "--demo" not in sys.argv:
        from agents.preflight import run_preflight, FAIL
        checks = run_preflight()
        print_preflight(checks)
        if any(status == FAIL for status, _ in checks.values()):
            if not Confirm.ask("[bold red]Some connections failed. Continue anyway?[/bold red]", default=False):
                console.print("Stopped. Nothing was posted. Fix ai-sales-system/.env and run again.")
                return

    # The startup idea to feed the CEO
    
    startup_idea = Prompt.ask(
        "[bold cyan]Enter your Startup Idea[/bold cyan]", 
        default="ConvoSol AI Sales OS - Automated B2B lead generation and personalized outreach"
    )

    # Initialize and run the Orchestrator
    ceo = CEOAgent()
    try:
        final_results = ceo.run(startup_idea)
        
        # Final Success Table
        print_final_summary(final_results)
        
    except Exception as e:
        console.print(f"\n[bold red]❌ FATAL SYSTEM ERROR:[/bold red] {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()
