"""Runs the real app against made-up letters, a temporary DATA_DIR and a fake
Claude, so tests never touch private data or cost anything."""
import json
import os
import tempfile
import threading
from types import SimpleNamespace

import anthropic
import httpx
import pytest
from werkzeug.serving import make_server

ORIGIN_SECRET = 'test-origin-secret'
INGEST_TOKEN = 'test-ingest-token'

V1_LETTER = 'Dear Abby,\n\nYou are my favorite otter.\n\nLove Forever,\n-Travis'


def make_doc(letter_id, date, number, body):
  return {
      'id': letter_id,
      'date': date,
      'number': number,
      'letter': f'Dear Abby,\n\n{body}\n\nLove Forever,\n-Travis',
  }


CORPUS = {
    doc['id']: doc for doc in [
        make_doc('<1@test>', '2020-03-01T23:30:00', '#1',
                 'I love your pancakes.'),
        make_doc('<2@test>', '2024-07-04T08:00:00', '#199B',
                 'I love our lighthouse.'),
    ]
}

# The app reads its settings and data files on import, so set them up first.
# Values already in the environment win over the developer's .env file.
DATA_DIR = tempfile.mkdtemp(prefix='love-letters-test-')
os.environ.update(DATA_DIR=DATA_DIR,
                  ORIGIN_SECRET=ORIGIN_SECRET,
                  INGEST_TOKEN=INGEST_TOKEN,
                  ANTHROPIC_API_KEY='unused',
                  OPENROUTER_API_KEY='unused')
os.environ.pop('FLASK_DEBUG', None)
with open(os.path.join(DATA_DIR, 'v1_letters.json'), 'w') as f:
  json.dump([V1_LETTER], f)

import app as app_module  # noqa: E402
import db  # noqa: E402
import generate_v5  # noqa: E402
import letters  # noqa: E402


@pytest.fixture(autouse=True)
def clean_data():
  """Every test starts with no favorites and the same small corpus."""
  conn = db.connect()
  conn.execute('DELETE FROM favorites')
  conn.commit()
  conn.close()

  letters.DATABASE.clear()
  letters.DATABASE.update(CORPUS)
  if os.path.exists(letters.SEARCH_DOCS_PATH):
    os.remove(letters.SEARCH_DOCS_PATH)


@pytest.fixture
def client():
  """Talks to the app directly, without the password gate's header."""
  return app_module.app.test_client()


@pytest.fixture(scope='session')
def base_url():
  """The app as seen through the password gate, which adds the origin secret."""

  def through_gate(environ, start_response):
    environ['HTTP_X_ORIGIN_SECRET'] = ORIGIN_SECRET
    return app_module.app(environ, start_response)

  server = make_server('127.0.0.1', 0, through_gate, threaded=True)
  threading.Thread(target=server.serve_forever, daemon=True).start()
  yield f'http://127.0.0.1:{server.server_port}'
  server.shutdown()


@pytest.fixture(autouse=True)
def no_outside_requests(request, base_url):
  """Pages have to work without loading anything from other sites."""
  if 'page' not in request.fixturenames:
    yield
    return

  outside = []

  def block(route):
    outside.append(route.request.url)
    route.abort()

  request.getfixturevalue('context').route(
      lambda url: not url.startswith(base_url), block)
  yield
  assert outside == []


class FakeClaude:
  """Stands in for the Anthropic client. Call hold() to keep a letter "being
  written" until release()."""

  def __init__(self):
    self.reply = 'Dear Abby,\n\nA vibed letter.\n\nLove Forever,\n-Travis'
    self.error = None
    self.stop_reason = 'end_turn'
    self.prompts = []
    self._ready = threading.Event()
    self._ready.set()
    self.messages = SimpleNamespace(create=self._create)

  def hold(self):
    self._ready.clear()

  def release(self):
    self._ready.set()

  def fail_overloaded(self):
    response = httpx.Response(529, request=httpx.Request('POST', 'http://test'))
    self.error = anthropic.APIStatusError('overloaded',
                                          response=response,
                                          body=None)

  def fail_connection(self):
    request = httpx.Request('POST', 'http://test')
    self.error = anthropic.APIConnectionError(request=request)

  def fail_refusal(self):
    self.stop_reason = 'refusal'

  def recover(self):
    self.error = None
    self.stop_reason = 'end_turn'

  def _create(self, **kwargs):
    self.prompts.append(kwargs['messages'][0]['content'])
    self._ready.wait(timeout=20)
    if self.error:
      raise self.error
    return SimpleNamespace(stop_reason=self.stop_reason, content=[
        SimpleNamespace(type='thinking', thinking='Hmm.'),
        SimpleNamespace(type='text', text=self.reply),
    ])


class FakeOpenRouter:
  """Answers every model with `reply`, except those given a response in
  `responses`, by model id."""

  def __init__(self):
    self.reply = 'Dear Abby,\n\nOOH YEAH.\n\nLove Forever,\n-Travis'
    self.responses = {}
    self.requests = []

  @staticmethod
  def letter(text):
    return httpx.Response(200, json={'choices': [{'message': {'content': text}}]})

  @staticmethod
  def failure(status, message='Nope'):
    return httpx.Response(status, json={'error': {'message': message}})

  def respond_to_all(self, response):
    self.responses = {model.id: response for model in generate_v5.MODELS}

  def post(self, url, *, json, **kwargs):
    self.requests.append(json)
    response = self.responses.get(json['model'], self.letter(self.reply))
    if isinstance(response, Exception):
      raise response
    return response


@pytest.fixture
def openrouter(monkeypatch):
  fake = FakeOpenRouter()
  monkeypatch.setattr(generate_v5.httpx, 'post', fake.post)
  # Try the lineup in order, so tests know who gets asked first
  monkeypatch.setattr(generate_v5.random, 'sample', lambda items, n: items[:n])
  return fake


@pytest.fixture
def claude(monkeypatch):
  fake = FakeClaude()
  monkeypatch.setattr(anthropic, 'Anthropic', lambda **kwargs: fake)
  yield fake
  fake.release()
