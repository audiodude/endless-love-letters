import re

# Single characters only, so positions in folded text match the original.
# 'İ' is the one character whose lowercase form is longer than itself.
_FOLD = str.maketrans('‘’“”\n\u00a0İ', '\'\'""  i')


def _fold(text):
  return text.translate(_FOLD).lower()


def parse_query(query):
  """Splits a query into words and "quoted phrases"."""
  terms = re.findall(r'"([^"]+)"|([^\s"]+)', _fold(query))
  return [
      term for term in (' '.join((phrase or word).split())
                        for phrase, word in terms) if term
  ]


def _highlight(letter, terms):
  """Splits a letter into parts, marking the ones that match."""
  folded = _fold(letter)
  is_match = bytearray(len(letter))
  for term in terms:
    for match in re.finditer(re.escape(term), folded):
      is_match[match.start():match.end()] = b'\1' * len(term)

  parts = []
  start = 0
  for end in range(1, len(letter) + 1):
    if end == len(letter) or is_match[end] != is_match[start]:
      parts.append({'text': letter[start:end], 'match': bool(is_match[start])})
      start = end
  return parts


def search(docs, query, oldest_first=False, offset=0, limit=20):
  """Finds letters containing every term. Returns (total, page of results)."""
  terms = parse_query(query)
  if not terms:
    return 0, []

  found = []
  for doc in docs:
    folded = _fold(doc['letter'])
    if all(term in folded for term in terms):
      found.append(doc)
  # Letters without a date go last when sorting newest first
  found.sort(key=lambda doc: doc.get('date') or '', reverse=not oldest_first)

  return len(found), [{
      'id': doc['id'],
      'date': doc.get('date'),
      'number': doc.get('number'),
      'parts': _highlight(doc['letter'], terms),
  } for doc in found[offset:offset + limit]]
