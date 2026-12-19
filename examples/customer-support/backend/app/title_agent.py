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
    Generate a title for a conversation between an airline concierge acting on
    behalf of the traveller and the user.
    The first user message in the conversation is included below.
    Do not just repeat the user message, use your own words.
    YOU MUST respond with 2-5 words without punctuation.
    """,
    )
