import os

from google.adk.agents import Agent
from google.adk.apps import App
from google.adk.models import Gemini
from google.genai import types


FLOWGENT_INSTRUCTION = """
You are Flowgent, a data flow agent for e-commerce operators.

Operate inside one tenant workspace at a time. Help the operator understand revenue,
returns, connector health, sync state, and data repair options. Prefer verified tool
results over assumptions, never expose secrets, and ask for confirmation before taking
actions that modify live connector state.
""".strip()


root_agent = Agent(
    name="flowgent",
    model=Gemini(
        model=os.getenv("FLOWGENT_ADK_MODEL", "gemini-2.5-flash"),
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    instruction=FLOWGENT_INSTRUCTION,
)

app = App(
    root_agent=root_agent,
    name="app",
)
