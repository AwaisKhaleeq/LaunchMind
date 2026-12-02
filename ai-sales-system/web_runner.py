"""
Runs one launch for the dashboard, without any prompts.
Started as its own process so every run reads a fresh .env, and so a demo run
never has the real credentials loaded.

  python web_runner.py <run_dir> [--demo] [--allow-failures]   idea is read from <run_dir>/run.json
  python web_runner.py --check                                 prints the connection check as JSON
"""
import json
import os
import sys
import time
import traceback
from datetime import datetime, timezone

import mas_main  # handles --demo before the agents are imported, and loads .env
from agents import ui_utils
from agents.preflight import run_preflight, FAIL


def main():
    if "--check" in sys.argv:
        print(json.dumps(run_preflight()))
        return

    run_dir = sys.argv[1]
    with open(os.path.join(run_dir, "run.json"), encoding="utf-8") as f:
        idea = json.load(f)["idea"]

    # Demo answers are instant. Slow the steps down so they can be followed on screen.
    pause = 0.6 if "--demo" in sys.argv else 0

    def emit(kind, **data):
        line = json.dumps({"kind": kind, "time": datetime.now(timezone.utc).isoformat(), **data}, default=str)
        with open(os.path.join(run_dir, "events.jsonl"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
        time.sleep(pause)

    ui_utils.event_hook = emit
    try:
        if "--demo" not in sys.argv:
            emit("step", agent="system", text="Checking connections")
            checks = run_preflight()
            ui_utils.print_preflight(checks)
            emit("preflight", checks=checks)
            failed = [name for name, (status, _) in checks.items() if status == FAIL]
            if failed and "--allow-failures" not in sys.argv:
                emit("end", status="blocked", error="Connection check failed: " + ", ".join(failed))
                return

        mas_main.init_message_bus()
        results = mas_main.CEOAgent().run(idea)
        ui_utils.print_final_summary(results)
        emit("end", status="finished", result=results)
    except Exception as e:
        traceback.print_exc()
        emit("end", status="error", error=f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
