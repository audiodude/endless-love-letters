import json
import os
import re

DATA_DIR = os.environ.get('DATA_DIR', '.')

SEARCH_DOCS_PATH = os.path.join(DATA_DIR, 'search_documents.jsonl')
V1_LETTERS_PATH = os.path.join(DATA_DIR, 'v1_letters.json')

V1_LETTERS = []
if os.path.exists(V1_LETTERS_PATH):
  with open(V1_LETTERS_PATH) as f:
    V1_LETTERS = json.load(f)

# Email Message-ID -> letter text. Held in memory, so the app has to run as a
# single process for newly added letters to show up everywhere.
DATABASE = {}
if os.path.exists(SEARCH_DOCS_PATH):
  with open(SEARCH_DOCS_PATH) as f:
    for line in f:
      if line.strip():
        doc = json.loads(line)
        DATABASE[doc['id']] = doc['letter']


def _words(letter):
  return ' '.join(re.findall(r'\w+', letter.lower()))


def add_letters(letters):
  """Saves (id, text) pairs that aren't known yet. Returns how many were new.

  Letters are also compared by text, because some were sent and then forwarded.
  """
  known = {_words(letter) for letter in DATABASE.values()}
  new = {}
  for letter_id, letter in letters:
    words = _words(letter)
    if letter_id in DATABASE or letter_id in new or words in known:
      continue
    known.add(words)
    new[letter_id] = letter

  if new:
    with open(SEARCH_DOCS_PATH, 'a') as f:
      for letter_id, letter in new.items():
        f.write('\n' + json.dumps({'id': letter_id, 'letter': letter}))
    DATABASE.update(new)
  return len(new)
