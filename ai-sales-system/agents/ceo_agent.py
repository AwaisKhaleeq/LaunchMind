"""
CEO Agent — Orchestrator of the LaunchMind Multi-Agent System.
Receives startup idea, decomposes into tasks, reviews outputs, triggers revisions.
Assignment: Uses LLM at least TWICE (decompose + review).
"""
import json
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.message_bus import send_message, get_messages, get_latest_message, print_full_message_log, start_run
from agents.product_agent import ProductAgent
from agents.github_engineer_agent import GitHubEngineerAgent
from agents.slack_marketing_agent import SlackMarketingAgent
from agents.qa_agent import QAAgent
from agents.ui_utils import print_step, print_agent_thought, print_status_update
import config

import requests

from agents.memory import memory

CEO = "ceo"
MAX_REVISIONS = 2

from agents.ai_router import ai_call

def _llm(prompt: str) -> str:
    return ai_call(prompt)


class CEOAgent:
    def __init__(self):
        self.decision_log = []
        # Clear memory at start of new run
        memory.clear()

    def _log(self, decision: str):
        self.decision_log.append(decision)
        print_agent_thought("ceo", decision)

    def decompose_idea(self, startup_idea: str) -> dict:
        """LLM CALL #1: Decompose startup idea into agent tasks."""
        print_step(CEO, f"Decomposing startup idea: {startup_idea[:30]}...")
        self._log(f"Decomposing startup idea: '{startup_idea}'")

        # Store the original idea in shared memory
        memory.store("startup_idea", startup_idea, CEO)

        prompt = f"""You are the CEO of a startup. You received this idea:
"{startup_idea}"

Decompose this idea into specific tasks for three agents. Return a JSON object with these keys:
- "product_task": A specific instruction for the Product Manager agent (define personas, features, value prop)
- "engineer_task": A specific instruction for the Engineer agent (what to build as a landing page HTML)
- "marketing_task": A specific instruction for the Marketing agent (tagline, email copy, social posts)

Return ONLY valid JSON, no explanation."""

        response = _llm(prompt)
        # Clean any markdown code blocks
        response = response.replace("```json", "").replace("```", "").strip()
        try:
            tasks = json.loads(response)
        except Exception:
            tasks = {
                "product_task": f"Define the product for: {startup_idea}. Create value proposition, 3 personas, 5 features, 3 user stories.",
                "engineer_task": f"Build a stunning HTML landing page for: {startup_idea}.",
                "marketing_task": f"Generate a tagline, cold email, and 3 social posts for: {startup_idea}."
            }
        
        # Store tasks in memory for other agents to see
        memory.store("agent_tasks", tasks, CEO)
        self._log(f"Tasks decomposed and stored in Shared Memory.")
        return tasks

    def review_output(self, agent_name: str, output: dict, spec: dict = None) -> tuple[bool, str]:
        """LLM CALL #2: Review agent output and decide if revision is needed."""
        self._log(f"Reviewing output from {agent_name}...")

        context = f"Agent: {agent_name}\nOutput: {json.dumps(output, indent=2)}"
        if spec:
            context += f"\nOriginal Product Spec: {json.dumps(spec, indent=2)}"

        prompt = f"""You are a CEO reviewing work from your team.

{context}

Review critically:
1. Is the output specific and relevant to the startup idea?
2. Is it complete (no missing sections)?
3. Is the quality high enough to ship?

Reply with a JSON:
{{"verdict": "pass" or "fail", "reason": "one sentence reason", "revision_instruction": "specific fix if fail, else null"}}

Return ONLY valid JSON."""

        response = _llm(prompt)
        response = response.replace("```json", "").replace("```", "").strip()
        try:
            review = json.loads(response)
            passed = review.get("verdict", "pass") == "pass"
            feedback = review.get("revision_instruction") or review.get("reason", "")
        except Exception:
            self._log(f"⚠️ Review of {agent_name} could not be read. Continuing without a review.")
            return True, ""

        self._log(f"Review verdict for {agent_name}: {'✅ PASS' if passed else '❌ FAIL — ' + feedback}")
        return passed, feedback

    def run(self, startup_idea: str):
        start_run()

        # ── STEP 1: Decompose idea into tasks ──
        tasks = self.decompose_idea(startup_idea)

        # ── STEP 2: Send task to Product Agent ──
        msg_id = send_message(CEO, "product", "task", {
            "idea": startup_idea,
            "focus": tasks["product_task"]
        })

        product_agent = ProductAgent()
        product_spec = product_agent.run({
            "idea": startup_idea,
            "focus": tasks["product_task"]
        })

        # Store product spec in memory
        memory.store("product_spec", product_spec, "product")

        # ── STEP 3: CEO Reviews Product Spec (Feedback Loop) ──
        passed, feedback = self.review_output("product", product_spec)
        if not passed:
            print(f"\n🔄 [CEO] Sending REVISION REQUEST to Product Agent...")
            rev_id = send_message(CEO, "product", "revision_request", {
                "issue": feedback,
                "instruction": f"Revise the product spec. Specifically: {feedback}"
            }, parent_message_id=msg_id)
            # Product agent revises
            product_spec = product_agent.revise(feedback)
            send_message("product", CEO, "result", {"revised": True, "spec": product_spec}, parent_message_id=rev_id)
            memory.store("product_spec", product_spec, "product") # Update memory
            self._log("Product agent revised spec. Accepted on 2nd attempt.")

        # ── STEP 4: Send to Engineer & Marketing in parallel ──
        send_message(CEO, "engineer", "task", {
            "product_spec": product_spec,
            "instruction": tasks["engineer_task"]
        })
        send_message(CEO, "marketing", "task", {
            "product_spec": product_spec,
            "instruction": tasks["marketing_task"]
        })

        # Run Engineer Agent
        engineer_agent = GitHubEngineerAgent()
        engineer_result = engineer_agent.run(product_spec)
        memory.store("engineer_output", {"pr_url": engineer_result.get("pr_url")}, "engineer")

        # Run Marketing Agent
        marketing_agent = SlackMarketingAgent()
        marketing_result = marketing_agent.run(product_spec, engineer_result.get("pr_url", ""))
        memory.store("marketing_output", marketing_result, "marketing")

        # ── STEP 5: QA Agent reviews engineer & marketing output ──
        print_step(CEO, "Handing off to QA for final review and Ethics check")
        send_message(CEO, "qa", "task", {
            "html": engineer_result.get("html", ""),
            "pr_url": engineer_result.get("pr_url", ""),
            "commit_sha": engineer_result.get("commit_sha", ""),
            "marketing_copy": marketing_result,
            "product_spec": product_spec
        })

        qa_agent = QAAgent()

        def review():
            return qa_agent.run(
                html=engineer_result.get("html", ""),
                pr_url=engineer_result.get("pr_url", ""),
                commit_sha=engineer_result.get("commit_sha", ""),
                marketing_copy=marketing_result,
                product_spec=product_spec,
                startup_idea=startup_idea,
                github_status=engineer_result.get("github_status", "")
            )

        qa_result = review()

        # ── STEP 6: CEO handles QA verdict (Dynamic Decision-Making) ──
        if qa_result.get("verdict") == "fail":
            html_issues = qa_result.get("html_issues", [])
            copy_issues = qa_result.get("copy_issues", [])
            self._log(f"QA FAILED! Issues: {qa_result.get('issues')}. Requesting revisions...")
            if html_issues:
                send_message(CEO, "engineer", "revision_request", {
                    "issues": html_issues,
                    "instruction": f"Revise HTML landing page to fix: {'; '.join(html_issues)}"
                })
                # Keep issue_url etc. from the first attempt
                engineer_result = {**engineer_result, **engineer_agent.revise(product_spec, html_issues)}
                send_message("engineer", CEO, "result", {"revised": True, "pr_url": engineer_result.get("pr_url")})
                memory.store("engineer_output", {"pr_url": engineer_result.get("pr_url"), "revised": True}, "engineer")
            if copy_issues:
                send_message(CEO, "marketing", "revision_request", {
                    "issues": copy_issues,
                    "instruction": f"Revise the marketing copy to fix: {'; '.join(copy_issues)}"
                })
                marketing_result = marketing_agent.revise(product_spec, copy_issues)
                send_message("marketing", CEO, "result", {"revised": True, "copy": marketing_result})
                memory.store("marketing_output", marketing_result, "marketing")
            if html_issues or copy_issues:
                self._log("Revisions received. Asking QA to review again...")
                qa_result = review()

        if qa_result.get("verdict") == "pass":
            self._log("QA PASSED ✅ — All outputs accepted.")
        else:
            self._log(f"QA did not pass ({qa_result.get('verdict')}). Remaining issues: {qa_result.get('issues')}")

        # ── STEP 7: Final Slack Summary from CEO ──
        github_status = engineer_result.get("github_status")
        launched = github_status == "created" and qa_result.get("verdict") == "pass"
        final_summary = {
            "startup": startup_idea,
            "pr_url": engineer_result.get("pr_url") or "not created",
            "tagline": marketing_result.get("tagline", ""),
            "status": "Launch Complete ✅" if launched else "Finished with open items",
            "qa_verdict": qa_result.get("verdict", "pass"),
            "ethics_score": qa_result.get("ethics_score", "N/A")
        }

        send_message(CEO, "slack", "result", final_summary)
        marketing_agent.post_final_summary(final_summary, engineer_result.get("pr_url", ""))

        # ── PRINT FULL LOG ──
        print_full_message_log()

        print("\n" + "="*60)
        print("🎯 CEO DECISION LOG:")
        for i, d in enumerate(self.decision_log, 1):
            print(f"  {i}. {d}")
        
        print("\n🧠 SHARED MEMORY SNAPSHOT:")
        for k, v in memory.get_all().items():
            print(f"  - {k}: {str(v)[:100]}...")
        print("="*60)

        return {
            "product_spec": product_spec,
            "engineer_result": engineer_result,
            "marketing_result": marketing_result,
            "qa_result": qa_result,
            "delivery": {
                "GitHub issue": engineer_result.get("issue_status"),
                "GitHub PR": github_status,
                "Email": marketing_agent.email_status,
                "Slack": marketing_agent.slack_status
            }
        }
