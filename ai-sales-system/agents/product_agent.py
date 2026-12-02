"""
Product Agent — Generates a structured product specification.
Assignment: Uses LLM to create value_proposition, personas, features, user_stories.
"""
import json
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.message_bus import send_message, get_latest_message
from agents.ui_utils import print_step
import config
import requests

AGENT = "product"

from agents.ai_router import ai_call, ask_for_json

def _llm(prompt: str) -> str:
    return ai_call(prompt)


class ProductAgent:
    def _generate_spec(self, idea_context: str) -> dict:
        prompt = f"""You are a senior Product Manager. Generate a complete product specification for:

{idea_context}

Return a JSON object with EXACTLY these fields:
{{
  "value_proposition": "One sentence describing what the product does and for whom",
  "personas": [
    {{"name": "...", "role": "...", "pain_point": "..."}},
    {{"name": "...", "role": "...", "pain_point": "..."}},
    {{"name": "...", "role": "...", "pain_point": "..."}}
  ],
  "features": [
    {{"name": "...", "description": "...", "priority": 1}},
    {{"name": "...", "description": "...", "priority": 2}},
    {{"name": "...", "description": "...", "priority": 3}},
    {{"name": "...", "description": "...", "priority": 4}},
    {{"name": "...", "description": "...", "priority": 5}}
  ],
  "user_stories": [
    "As a [user], I want to [action] so that [benefit]",
    "As a [user], I want to [action] so that [benefit]",
    "As a [user], I want to [action] so that [benefit]"
  ]
}}

Return ONLY valid JSON. Be specific and concrete, not generic."""

        return ask_for_json(_llm, prompt, "value_proposition", "product spec")

    def run(self, task: dict) -> dict:
        """Receive task from CEO and generate product spec."""
        print_step("product", "Generating Product Specification")
        idea = task.get("idea", "AI Sales Automation SaaS")
        focus = task.get("focus", "")
        context = f"Startup Idea: {idea}\nFocus: {focus}"

        spec = self._generate_spec(context)
        self.context, self.spec = context, spec  # needed by revise()

        print(f"   ✅ Value Proposition: {spec.get('value_proposition', '')[:80]}...")
        print(f"   ✅ {len(spec.get('personas', []))} Personas | {len(spec.get('features', []))} Features | {len(spec.get('user_stories', []))} User Stories")

        # Send spec to Engineer and Marketing
        send_message(AGENT, "engineer", "result", {"spec": spec})
        send_message(AGENT, "marketing", "result", {"spec": spec})
        # Send confirmation to CEO
        send_message(AGENT, "ceo", "confirmation", {"status": "Product spec ready", "spec_preview": spec.get("value_proposition", "")})

        return spec

    def revise(self, feedback: str) -> dict:
        """Revise the product spec based on CEO feedback."""
        print(f"\n🔄 [PRODUCT AGENT] Revising spec based on CEO feedback: {feedback}")
        spec = self._generate_spec(
            f"{self.context}\n\nYour previous spec was rejected:\n{json.dumps(self.spec, indent=2)}\n\n"
            f"Feedback: {feedback}\nRevise the spec to fix this. Keep to the same startup idea and do not invent statistics.")
        self.spec = spec
        print(f"   ✅ Spec revised successfully.")
        return spec
