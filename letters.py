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

# Email Message-ID -> the dict returned by parse_emails.parse_letter. Held in
# memory, so the app has to run as a single process for newly added letters to
# show up everywhere.
DATABASE = {}
if os.path.exists(SEARCH_DOCS_PATH):
  with open(SEARCH_DOCS_PATH) as f:
    for line in f:
      if line.strip():
        doc = json.loads(line)
        DATABASE[doc['id']] = doc


def _words(letter):
  return ' '.join(re.findall(r'\w+', letter.lower()))


def _save():
  # Written to the side and swapped in, so a crash can't leave half a file.
  temp_path = SEARCH_DOCS_PATH + '.tmp'
  with open(temp_path, 'w') as f:
    for doc in DATABASE.values():
      f.write(json.dumps(doc) + '\n')
  os.replace(temp_path, SEARCH_DOCS_PATH)


def add_letters(docs):
  """Saves new letters and updates known ones. Returns how many were new.

  Letters are also compared by text, because some were sent and then forwarded.
  """
  known = {_words(doc['letter']) for doc in DATABASE.values()}
  changed = {}
  added = 0
  for doc in docs:
    if doc['id'] not in DATABASE and doc['id'] not in changed:
      words = _words(doc['letter'])
      if words in known:
        continue
      known.add(words)
      added += 1
    if DATABASE.get(doc['id']) != doc:
      changed[doc['id']] = doc

  if changed:
    DATABASE.update(changed)
    _save()
  return added
