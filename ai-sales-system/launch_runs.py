"""
Launch room: start, watch and stop LaunchMind runs from the browser.

Every run has a folder data/runs/<id>/ with
  run.json      what was asked for (written once, by the dashboard)
  events.jsonl  what happened (appended by web_runner.py; the last event is "end")
  output.log    the raw terminal output
"""
import os

# Copied before config.py loads .env, so runs read the current .env file instead
# of the values from when the dashboard was started. Import this module first.
_BASE_ENV = dict(os.environ)

import json
import re
import subprocess
import sys
import threading
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse

from flask import Blueprint, abort, jsonify, render_template, request

ROOT = os.path.dirname(os.path.abspath(__file__))
RUNS_DIR = os.path.join(ROOT, "data", "runs")
RUNNER = os.path.join(ROOT, "web_runner.py")
MAX_IDEA = 2000

bp = Blueprint("launch", __name__)
_lock = threading.Lock()
_active = {"id": None, "proc": None}


@bp.before_request
def _local_only():
    """Another website open in the browser must not be able to start or read runs."""
    if urlparse("//" + request.host).hostname not in ("localhost", "127.0.0.1"):
        abort(403)
    # A cross-site page cannot set this header without a CORS permission we never give
    if request.method == "POST" and request.headers.get("X-LaunchMind") != "1":
        abort(403)


def _spawn_args() -> dict:
    env = {**_BASE_ENV, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1", "NO_COLOR": "1", "COLUMNS": "110"}
    return {"cwd": ROOT, "env": env, "stdin": subprocess.DEVNULL,
            "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}


def _run_dir(run_id: str) -> str:
    if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{4}", run_id):
        abort(404)
    path = os.path.join(RUNS_DIR, run_id)
    if not os.path.isfile(os.path.join(path, "run.json")):
        abort(404)
    return path


def _is_running(run_id: str) -> bool:
    return _active["id"] == run_id and _active["proc"] is not None and _active["proc"].poll() is None


def _read_events(path: str) -> list[dict]:
    events = []
    try:
        with open(os.path.join(path, "events.jsonl"), encoding="utf-8") as f:
            for line in f:
                if not line.endswith("\n"):
                    break  # still being written
                try:
                    events.append(json.loads(line))
                except ValueError:
                    pass  # half a line left by a stopped run
    except FileNotFoundError:
        pass
    return events


def _summary(run_id: str, path: str, events: list[dict], running: bool) -> dict:
    with open(os.path.join(path, "run.json"), encoding="utf-8") as f:
        run = json.load(f)
    end = next((e for e in reversed(events) if e["kind"] == "end"), None)
    if not end:
        status = "running" if running else "interrupted"
    elif end["status"] != "finished":
        status = end["status"]  # blocked | error | stopped
    elif "failed" in end["result"]["delivery"].values():
        status = "failed"
    elif end["result"]["qa_result"].get("verdict") != "pass":
        status = "attention"
    else:
        status = "success"
    return {**run, "id": run_id, "status": status,
            "ended_at": end["time"] if end else None, "error": end.get("error", "") if end else ""}


@bp.route("/launch")
def page():
    return render_template("launch.html", max_idea=MAX_IDEA)


@bp.route("/api/launch/check", methods=["POST"])
def check():
    """Connection check. Returns statuses only, never a key."""
    try:
        out = subprocess.run([sys.executable, RUNNER, "--check"], capture_output=True,
                             text=True, encoding="utf-8", timeout=120, **_spawn_args())
        return jsonify({"ok": True, "checks": json.loads(out.stdout.strip().splitlines()[-1])})
    except Exception as e:
        return jsonify({"ok": False, "error": f"The connection check could not run ({type(e).__name__})."}), 500


@bp.route("/api/launch/runs", methods=["POST"])
def start():
    data = request.get_json(silent=True) or {}
    idea = str(data.get("idea") or "").strip()
    mode = data.get("mode")
    if not idea:
        return jsonify({"ok": False, "error": "Describe your startup idea first."}), 400
    if len(idea) > MAX_IDEA:
        return jsonify({"ok": False, "error": f"Keep the idea under {MAX_IDEA} characters."}), 400
    if mode not in ("demo", "live"):
        return jsonify({"ok": False, "error": "Choose Demo or Live."}), 400
    if mode == "live" and data.get("confirm_live") is not True:
        return jsonify({"ok": False, "error": "A live run must be confirmed."}), 400

    with _lock:
        if _active["id"] and _is_running(_active["id"]):
            return jsonify({"ok": False, "error": "A run is already in progress.", "id": _active["id"]}), 409
        run_id = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
        path = os.path.join(RUNS_DIR, run_id)
        os.makedirs(path)
        with open(os.path.join(path, "run.json"), "w", encoding="utf-8") as f:
            json.dump({"idea": idea, "mode": mode, "started_at": datetime.now(timezone.utc).isoformat()}, f)
        cmd = [sys.executable, RUNNER, path]
        if mode == "demo":
            cmd.append("--demo")
        elif data.get("allow_failures") is True:
            cmd.append("--allow-failures")
        with open(os.path.join(path, "output.log"), "w", encoding="utf-8") as log_file:
            _active["proc"] = subprocess.Popen(cmd, stdout=log_file, stderr=subprocess.STDOUT, **_spawn_args())
        _active["id"] = run_id
    return jsonify({"ok": True, "id": run_id})


@bp.route("/api/launch/runs", methods=["GET"])
def history():
    ids = sorted(os.listdir(RUNS_DIR), reverse=True)[:30] if os.path.isdir(RUNS_DIR) else []
    runs = []
    for run_id in ids:
        path = os.path.join(RUNS_DIR, run_id)
        running = _is_running(run_id)  # before reading, so a run that just ended is not "interrupted"
        try:
            runs.append(_summary(run_id, path, _read_events(path), running))
        except (OSError, ValueError, KeyError):
            continue  # one unreadable folder must not hide the others
    return jsonify(runs)


@bp.route("/api/launch/runs/<run_id>")
def detail(run_id):
    path = _run_dir(run_id)
    running = _is_running(run_id)
    events = _read_events(path)
    after = max(0, request.args.get("after", 0, type=int))
    return jsonify({"run": _summary(run_id, path, events, running), "events": events[after:], "total": len(events)})


@bp.route("/api/launch/runs/<run_id>/log")
def run_log(run_id):
    try:
        with open(os.path.join(_run_dir(run_id), "output.log"), encoding="utf-8", errors="replace") as f:
            text = f.read()[-60000:]
    except FileNotFoundError:
        text = ""
    # Some AI providers take the key in the URL, and errors can quote that URL
    return jsonify({"log": re.sub(r"([?&]key=)[^&\s\"']+", r"\1***", text)})


@bp.route("/api/launch/runs/<run_id>/stop", methods=["POST"])
def stop(run_id):
    path = _run_dir(run_id)
    with _lock:
        if not _is_running(run_id):
            return jsonify({"ok": False, "error": "This run has already ended."}), 409
        _active["proc"].kill()
        _active["proc"].wait(timeout=10)
        with open(os.path.join(path, "events.jsonl"), "a", encoding="utf-8") as f:
            # Starts with a newline because the killed process may have left half a line
            f.write("\n" + json.dumps({
                "kind": "end", "time": datetime.now(timezone.utc).isoformat(), "status": "stopped",
                "error": "Stopped by you. Anything already posted or sent stays there."}) + "\n")
    return jsonify({"ok": True})
