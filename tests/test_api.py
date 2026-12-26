"""Access checks and the Gmail sync, which have no page to click through."""
import base64
from email.message import EmailMessage
import json

import pytest

import app as app_module
from conftest import CORPUS, INGEST_TOKEN, ORIGIN_SECRET
import letters
from parse_emails import parse_letter

GATE = {'X-Origin-Secret': ORIGIN_SECRET}
SYNC = {**GATE, 'Authorization': f'Bearer {INGEST_TOKEN}'}


def make_email(subject, html, message_id='<new@test>'):
  msg = EmailMessage()
  msg['Subject'] = subject
  msg['Message-ID'] = message_id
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

  results = client.get('/api/search?q=marmalade', headers=GATE).json
  assert [r['letter'] for r in results] == ['Dear Abby,\nMarmalade café.']
  with open(letters.SEARCH_DOCS_PATH) as f:
    saved = [json.loads(line) for line in f if line.strip()]
  assert saved == [{'id': '<new@test>', 'letter': results[0]['letter']}]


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
  assert parse_letter(make_email('Daily Love Letter #1',
                                 html)) == ('<new@test>', expected)
