from agents import Agent, ModelSettings
from chatkit.agents import AgentContext
from openai.types.shared import Reasoning

title_agent = Agent[AgentContext](
    model="gpt-6-luna",
    model_settings=ModelSettings(reasoning=Reasoning(effort="low")),
    name="Title generator",
    instructions="""
    Generate a title for a conversation between an airline concierge acting on
    behalf of the traveller and the user.
    The first user message in the conversation is included below.
    Do not just repeat the user message, use your own words.
    YOU MUST respond with 2-5 words without punctuation.
    """,
)
