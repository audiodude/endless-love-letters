"""Access checks and the Gmail sync, which have no page to click through."""
import base64
from email.message import EmailMessage
import json

import httpx
import pytest

import app as app_module
from conftest import CORPUS, INGEST_TOKEN, ORIGIN_SECRET, make_doc
import generate_v5
import letters
from parse_emails import parse_letter
from search import parse_query, search

GATE = {'X-Origin-Secret': ORIGIN_SECRET}
SYNC = {**GATE, 'Authorization': f'Bearer {INGEST_TOKEN}'}


def make_email(subject, html, message_id='<new@test>'):
  msg = EmailMessage()
  msg['Subject'] = subject
  msg['Message-ID'] = message_id
  msg['Date'] = 'Tue, 05 Mar 2024 22:15:00 -0800'
  msg.set_content('plain text version')
  msg.add_alternative(html, subtype='html')
  return msg


def ingest(client, *emails):
  raw = [base64.b64encode(msg.as_bytes()).decode() for msg in emails]
  response = client.post('/api/ingest', json={'messages': raw}, headers=SYNC)
  assert response.status_code == 200
  return response.json


@pytest.mark.parametrize('path', ['/', '/search', '/api/search?q=love',
                                  '/api/v1-letter', '/api/favorites',
                                  '/static/css/style.css'])
def test_nothing_is_served_without_the_origin_secret(client, path):
  assert client.get(path).status_code == 403
  wrong = {'X-Origin-Secret': 'wrong'}
  assert client.get(path, headers=wrong).status_code == 403
  assert client.get(path, headers=GATE).status_code == 200


def test_unset_origin_secret_locks_everyone_out(client, monkeypatch):
  monkeypatch.setitem(app_module.app.config, 'ORIGIN_SECRET', None)
  assert client.get('/', headers={'X-Origin-Secret': ''}).status_code == 403


@pytest.mark.parametrize('authorization', [None, 'Bearer wrong', 'Bearer '])
def test_ingest_needs_its_token(client, authorization):
  headers = {**GATE}
  if authorization is not None:
    headers['Authorization'] = authorization
  response = client.post('/api/ingest', json={'messages': []}, headers=headers)
  assert response.status_code == 401


def test_new_letter_is_searchable_and_saved(client):
  letter = make_email('Daily Love Letter #1',
                      '<div>Dear Abby,</div><div>Marmalade café.</div>')
  assert ingest(client, letter) == {'received': 1, 'letters': 1, 'added': 1}

  found = client.get('/api/search?q=marmalade', headers=GATE).json
  assert found['total'] == 1
  with open(letters.SEARCH_DOCS_PATH) as f:
    saved = {doc['id']: doc for doc in map(json.loads, f)}
  assert len(saved) == len(CORPUS) + 1
  assert saved['<new@test>'] == {
      'id': '<new@test>',
      'date': '2024-03-05T22:15:00',
      'number': '#1',
      'letter': 'Dear Abby,\nMarmalade café.',
  }


def test_known_letter_without_a_date_gets_one(client):
  letter = make_email('Daily Love Letter #7', '<div>Marmalade.</div>')
  letters.DATABASE['<new@test>'] = {'id': '<new@test>', 'letter': 'Marmalade.'}
  assert ingest(client, letter)['added'] == 0
  assert letters.DATABASE['<new@test>']['date'] == '2024-03-05T22:15:00'
  assert letters.DATABASE['<new@test>']['number'] == '#7'


def test_known_letters_are_skipped(client):
  html = '<div>Dear Abby,</div><div>Marmalade.</div>'
  original = make_email('Daily Love Letter #1', html)
  resent = make_email('Daily Love Letter #1', html, '<resent@test>')
  assert ingest(client, original, resent)['added'] == 1
  assert ingest(client, original)['added'] == 0
  assert len(letters.DATABASE) == len(CORPUS) + 1


@pytest.mark.parametrize('subject', ['Re: Daily Love Letter #1', 'Groceries'])
def test_other_emails_are_ignored(subject):
  assert parse_letter(make_email(subject, '<div>Hello</div>')) is None


@pytest.mark.parametrize('html, expected', [
    # Gmail on the web
    ('<div dir="ltr">Dear Abby,<div><br></div><div>One.</div></div>',
     'Dear Abby,\n\nOne.'),
    # Gmail on a phone: text directly in the body, no wrapping div
    ('Dear Abby,<div dir="auto"><br></div><div dir="auto">One.</div>',
     'Dear Abby,\n\nOne.'),
    # A quoted email under the letter isn't part of it
    ('<div>One.</div><div class="gmail_quote"><div class="gmail_attr">On '
     'Monday Abby wrote:</div><div>Earlier.</div></div>', 'One.'),
    # Just a forwarded letter
    ('<div><br></div><div class="gmail_quote"><div class="gmail_attr">'
     'Forwarded message</div><div>One.</div></div>', 'One.'),
])
def test_letter_text(html, expected):
  parsed = parse_letter(make_email('Daily Love Letter #1', html))
  assert parsed['letter'] == expected


@pytest.mark.parametrize('subject, number', [
    ('Daily Love Letter #1', '#1'),
    ('Daily Love Letter  #1 &  #2', '#1 & #2'),
    ('Fwd: Daily Love Letter #199B', '#199B'),
    ('Daily Love Letter', ''),
])
def test_letter_number(subject, number):
  assert parse_letter(make_email(subject, '<div>Hi</div>'))['number'] == number


@pytest.mark.parametrize('query, terms', [
    ('Beach  Sunset', ['beach', 'sunset']),
    ('"beach sunset" love', ['beach sunset', 'love']),
    ('“beach sunset”', ['beach sunset']),
    ('it’s "unfinished', ["it's", 'unfinished']),
    (' "" " " ', []),
])
def test_parse_query(query, terms):
  assert parse_query(query) == terms


def find(text, query):
  total, results = search([make_doc('<x>', None, None, text)], query)
  assert total == len(results)
  return [part['text'] for r in results for part in r['parts'] if part['match']]


@pytest.mark.parametrize('text, query, matches', [
    ('Sunset at the beach', 'beach sunset', ['Sunset', 'beach']),
    ('Sunset at the beach', '"beach sunset"', []),
    ('Sunset at the beach', 'beach mountain', []),
    ('A quiet\nbeach', '"quiet beach"', ['quiet\nbeach']),
    ('I don’t mind', "don't", ['don’t']),
    ('🦦🦦 İ otters', 'otter', ['otter']),
    ('pancake', 'panca cake', ['pancake']),
    ('Is 1+1 (really) 2?', '1+1 (really)', ['1+1', '(really)']),
])
def test_search_matches(text, query, matches):
  assert find(text, query) == matches


def test_search_parts_add_up_to_the_letter():
  doc = CORPUS['<1@test>']
  _, [result] = search([doc], 'a')
  assert ''.join(p['text'] for p in result['parts']) == doc['letter']


def test_search_sorts_by_date_and_pages():
  docs = [make_doc(str(day), f'2024-01-{day:02}T00:00:00', '', 'Hi')
          for day in (3, 1, 5, 2, 4)] + [make_doc('undated', None, '', 'Hi')]

  def ids(**kwargs):
    total, results = search(docs, 'hi', **kwargs)
    assert total == 6
    return [r['id'] for r in results]

  assert ids() == ['5', '4', '3', '2', '1', 'undated']
  assert ids(limit=2) == ['5', '4']
  assert ids(limit=2, offset=2) == ['3', '2']
  assert ids(offset=6) == []
  assert ids(oldest_first=True)[1:] == ['1', '2', '3', '4', '5']


@pytest.mark.parametrize('failure', [
    httpx.Response(404, json={'error': {'message': 'No endpoints found'}}),
    httpx.Response(402, json={'error': {'message': 'Too many at once'}},
                   headers={'Retry-After': '3'}),
    httpx.Response(200, json={'error': {'message': 'Upstream error'}}),
    httpx.Response(200, json={'choices': [{'message': {'content': None}}]}),
    httpx.Response(200, json={'choices': [{'message': {'content': ' \n'}}]}),
    httpx.ReadTimeout('Too slow'),
])
def test_v5_moves_on_to_the_next_model(openrouter, failure):
  first, second = generate_v5.MODELS[:2]
  openrouter.responses[first.id] = failure
  assert generate_v5.generate_v5() == (openrouter.reply, second)


def test_v5_stops_when_out_of_money(openrouter):
  openrouter.respond_to_all(openrouter.failure(402, 'Insufficient credits'))
  with pytest.raises(generate_v5.OutOfMoneyError):
    generate_v5.generate_v5()
  assert len(openrouter.requests) == 1


@pytest.mark.parametrize('model', generate_v5.MODELS, ids=lambda m: m.name)
def test_v5_examples_fit_the_model(model):
  for i in range(300):
    letters.DATABASE[str(i)] = make_doc(str(i), None, None, 'x' * 500)
  examples = generate_v5.pick_examples(model)
  tokens = sum(len(e) + 5 for e in examples) / generate_v5.CHARS_PER_TOKEN
  assert 5 < len(examples) <= generate_v5.MAX_EXAMPLES
  assert tokens + model.max_tokens < model.context


@pytest.mark.parametrize('params', ['', 'q=', 'q=%22'])
def test_empty_search_finds_nothing(client, params):
  response = client.get(f'/api/search?{params}', headers=GATE)
  assert response.json == {'total': 0, 'letters': []}


def test_bad_offset_is_ignored(client):
  for offset in ('-5', 'abc'):
    found = client.get(f'/api/search?q=love&offset={offset}', headers=GATE).json
    assert len(found['letters']) == 2
