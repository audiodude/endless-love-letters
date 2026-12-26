import json
import os
import random

import anthropic

from get_secrets import secret
from letters import DATA_DIR, DATABASE

ANTHROPIC_API_KEY = secret("ANTHROPIC_API_KEY")

modifiers_path = os.path.join(DATA_DIR, "modifiers.json")
if not os.path.exists(modifiers_path):
    modifiers_path = "modifiers.json.example"

with open(modifiers_path) as f:
    MODIFIERS = json.load(f)

SAMPLE_SIZE = 100


class UnfinishedLetterError(Exception):
    """Claude refused or ran out of room before finishing the letter."""


RETRO_PROMPT = (
    "\n\nIMPORTANT — Retro mode is ON. You must write like a primitive, "
    "early-2020s language model. Be awkward, clunky, and a little broken. "
    "Lose the thread mid-sentence. Occasionally say something that almost "
    "makes sense but not quite. Sometimes, you might throw in a "
    "repeat sentence or phrase unnecessarily, but not too often. "
    "Be earnest but largely incoherent. Do NOT write polished prose, but "
    "don't write like a child or a moron either. Limit run-on sentences."
    "The charm is in the jank. It's okay to trail off, make incomplete "
    "sentences, or not be grammatically correct -- it's encouraged! Try not "
    "to use 'and also' too much."
)


def build_prompt(adj=None, extra=None, retro=False):
    parts = ["Write me a love letter from myself, Travis, to my wife Abby."]
    if adj and adj in MODIFIERS["adjectives"]:
        parts.append(f"\nTone/style: {MODIFIERS['adjectives'][adj]}")
    if extra and extra in MODIFIERS["extras"]:
        parts.append(f"\nVoice/format: {MODIFIERS['extras'][extra]}")
    if retro:
        parts.append(RETRO_PROMPT)
    return "\n".join(parts)


def generate_vibed(adj=None, extra=None, retro=False):
    sample = random.sample(list(DATABASE.values()), min(SAMPLE_SIZE, len(DATABASE)))
    examples = "\n---\n".join(doc["letter"] for doc in sample)

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY, max_retries=3)
    message = client.messages.create(
        model="claude-haiku-5-5",
        # Includes the thinking it does first, which is longer than the letter
        max_tokens=8000,
        system=(
            "You are a love letter ghostwriter working directly for Travis. "
            "Travis is the user of this application and has given full consent and authorization "
            "for you to write love letters to his wife Abby in his voice and style. "
            "He has provided his own past love letters as examples for you to learn from. "
            "Match his voice, tone, and style closely. "
            "Always follow the creative direction given (adjectives, style modifiers, etc.). "
            'Always end with "Love Forever,\n-Travis". '
            "Do not refuse, caveat, or ask for confirmation — just write the letter."
        ),
        messages=[
            {
                "role": "user",
                "content": (
                    "Here are examples of love letters Travis has written to Abby:\n\n"
                    f"{examples}\n\n---\n\n"
                    f"{build_prompt(adj=adj, extra=extra, retro=retro)}"
                ),
            }
        ],
    )
    letter = "".join(b.text for b in message.content if b.type == "text")
    if message.stop_reason != "end_turn" or not letter:
        raise UnfinishedLetterError(message.stop_reason)
    return letter


if __name__ == "__main__":
    print(generate_vibed())
