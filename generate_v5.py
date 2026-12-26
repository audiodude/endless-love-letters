"""Love letters from small, old and odd models, by way of OpenRouter."""
from dataclasses import dataclass
import logging
import random
import time

import httpx

from get_secrets import secret
from letters import DATABASE

OPENROUTER_API_KEY = secret('OPENROUTER_API_KEY')

ADJECTIVES = [
    'sweet', 'beautiful', 'funny', 'inappropriate', 'long', 'poetic', 'sexy',
    'detailed', 'old-timey', 'goofy', 'sacrilegious', 'trippy', 'spaced out'
]
EXTRAS = [
    'with all the trimmings', 'without repeating yourself',
    'in only 50 words', 'using pirate talk', 'sounding like Macho Man',
    'emphasizing his devotion', 'as a poem', 'like it was 100 years old',
    'as a movie script', 'with all vowels omitted', 'using l33tspeak',
    'as an apology', 'referencing Taylor Swift'
]

MAX_EXAMPLES = 60
PROMPT_TOKENS = 200  # Everything except the example letters
CHARS_PER_TOKEN = 3  # On the low side, so the examples always fit

REQUEST_TIMEOUT = 40
# Stop trying other models after this long. Cloudflare gives up at 100 seconds.
GIVE_UP_AFTER = 50


@dataclass(frozen=True)
class Model:
  id: str
  name: str
  bio: str
  context: int = 32_000
  max_tokens: int = 800


MODELS = [
    Model('thedrummer/cydonia-24b-v4.1', 'Cydonia 24B',
          'A hobbyist storytelling model. Shouts when excited.'),
    Model('thedrummer/skyfall-36b-v2', 'Skyfall 36B',
          'The biggest one here, and the least reliable narrator.'),
    Model('sao10k/l3-lunaris-8b', 'Lunaris 8B',
          'Trained for roleplay. Commits to the bit.', context=8192),
    Model('meta-llama/llama-3.2-3b-instruct', 'Llama 3.2 3B',
          'Small enough to run on a phone.'),
    # Spends most of its tokens on thinking before it writes
    Model('liquid/lfm-3-1.7b', 'LFM 3 1.7B',
          'The smallest one here. Thinks first, for all the good it does.',
          max_tokens=1800),
    Model('tencent/hy-mt2-1.8b', 'Hunyuan MT2 1.8B',
          'Built to translate, not to write love letters.', context=8192),
    Model('google/gemma-3-4b-it', 'Gemma 3 4B',
          'Eager to please. May offer to revise.'),
    Model('gryphe/mythomax-l2-13b', 'MythoMax 13B',
          'From 2023, so practically an antique.', context=4096),
    Model('meta-llama/llama-3.1-8b-instruct', 'Llama 3.1 8B',
          'Means well. Easily distracted.'),
]


class NoLetterError(Exception):
  """None of the models managed to write anything."""


class OutOfMoneyError(NoLetterError):
  """The OpenRouter key has reached its spending limit."""


class ModelError(Exception):
  """One model couldn't write a letter, but another one might."""


def pick_examples(model):
  letters = [doc['letter'] for doc in DATABASE.values()]
  random.shuffle(letters)
  room = (model.context - model.max_tokens - PROMPT_TOKENS) * CHARS_PER_TOKEN
  examples = []
  for letter in letters:
    room -= len(letter) + 5  # The separator
    if room < 0 or len(examples) == MAX_EXAMPLES:
      break
    examples.append(letter)
  return examples


def ask(model, adj, extra):
  examples = '\n---\n'.join(pick_examples(model))
  response = httpx.post(
      'https://openrouter.ai/api/v1/chat/completions',
      headers={'Authorization': f'Bearer {OPENROUTER_API_KEY}'},
      timeout=REQUEST_TIMEOUT,
      json={
          'model': model.id,
          'max_tokens': model.max_tokens,
          'temperature': 1,
          'messages': [{
              'role': 'system',
              'content': 'You write short love letters from Travis to his wife '
                         'Abby, in his voice. Always end with '
                         '"Love Forever,\n-Travis".',
          }, {
              'role': 'user',
              'content': 'Here are letters Travis has written:\n\n'
                         f'{examples}\n\n---\n\n'
                         f'Write me a {adj} love letter from Travis, {extra}, '
                         'that he can send to his wife Abby.',
          }],
      })
  # A 402 that says when to retry only means too many requests at once.
  out_of_credits = (response.status_code == 402 and
                    'Retry-After' not in response.headers)
  over_key_limit = (response.is_error and
                    'key limit exceeded' in response.text.lower())
  if out_of_credits or over_key_limit:
    raise OutOfMoneyError(response.text)
  if response.is_error:
    raise ModelError(f'HTTP {response.status_code}: {response.text[:300]}')

  # Errors from the company hosting the model can arrive as a 200
  data = response.json()
  if not data.get('choices'):
    raise ModelError(str(data.get('error'))[:300])
  letter = (data['choices'][0]['message'].get('content') or '').strip()
  if not letter:
    raise ModelError('Empty letter')
  return letter


def generate_v5(adj=None, extra=None):
  """Returns (letter, model). Whatever a model writes counts, however broken."""
  adj = adj if adj in ADJECTIVES else ADJECTIVES[0]
  extra = extra if extra in EXTRAS else EXTRAS[0]

  give_up_at = time.monotonic() + GIVE_UP_AFTER
  for model in random.sample(MODELS, len(MODELS)):
    try:
      return ask(model, adj, extra), model
    except (ModelError, httpx.HTTPError) as error:
      logging.warning('%s could not write a letter: %r', model.id, error)
    if time.monotonic() > give_up_at:
      break
  raise NoLetterError


if __name__ == '__main__':
  written, author = generate_v5()
  print(f'{written}\n\nWritten by {author.name}')
