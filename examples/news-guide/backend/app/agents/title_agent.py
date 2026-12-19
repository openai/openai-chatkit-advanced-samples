import os

from agents import Agent
from chatkit.agents import AgentContext


def create_title_agent() -> Agent[AgentContext] | None:
    model = os.environ.get("CHATKIT_TITLE_MODEL", "").strip()
    if not model:
        return None

    return Agent[AgentContext](
        model=model,
        name="Title generator",
        instructions="""
    Generate a short conversation title for a news editorial assistant
    chatting with a user. The first user message in the thread is
    included below to provide context. Use your own words, respond with
    2-5 words, and avoid punctuation.
    """,
    )
