import base64
import email
import functools
import hashlib
import hmac
import json
import os
import random

import anthropic
import flask

import db
from generate_v5 import (ADJECTIVES, EXTRAS, NoLetterError, OutOfMoneyError,
                         generate_v5)
from generate_vibed import MODIFIERS, UnfinishedLetterError, generate_vibed
from get_secrets import secret
from letters import DATABASE, V1_LETTERS, add_letters
from parse_emails import parse_letter
from search import search as search_letters

SEARCH_PAGE_SIZE = 20

app = flask.Flask(__name__)
app.config['ORIGIN_SECRET'] = secret('ORIGIN_SECRET')
app.config['INGEST_TOKEN'] = secret('INGEST_TOKEN')


@functools.cache
def file_version(filename):
  with open(os.path.join(app.static_folder, filename), 'rb') as f:
    return hashlib.sha256(f.read()).hexdigest()[:12]


@app.url_defaults
def add_static_version(endpoint, values):
  # Browsers and Cloudflare keep static files for hours. A new address for each
  # version means a deploy takes effect right away.
  if endpoint == 'static':
    values['v'] = file_version(values['filename'])


def secret_matches(given, expected):
  return bool(expected) and hmac.compare_digest(given.encode(),
                                                expected.encode())


@app.before_request
def require_origin_secret():
  # Only the Cloudflare password gate knows this secret, so requests sent
  # straight to the host can't skip the gate. Not enforced in debug mode.
  if app.debug:
    return
  if not secret_matches(flask.request.headers.get('X-Origin-Secret', ''),
                        app.config['ORIGIN_SECRET']):
    flask.abort(403)


@app.route('/')
def index():
  return flask.render_template('index.html')


@app.route('/<version>')
def view(version):
  if version not in ('v1', 'v2', 'vibed', 'v5'):
    flask.abort(404)
  if version == 'vibed':
    return flask.render_template('vibed/view.html',
                                 adjectives=list(MODIFIERS['adjectives'].keys()),
                                 extras=list(MODIFIERS['extras'].keys()))
  if version == 'v5':
    return flask.render_template('v5/view.html',
                                 adjectives=ADJECTIVES,
                                 extras=EXTRAS)

  return flask.render_template(f'{version}/view.html')


@app.route('/favorites')
def favorites():
  return flask.render_template('v2/favorites.html')


@app.route('/<version>/favorites')
def favorites_legacy(version):
  return flask.redirect('/favorites')


@app.route('/api/v1-letter')
def v1_letter():
  return flask.jsonify({'letter': random.choice(V1_LETTERS)})


@app.route('/api/vibed-letter')
def vibed_letter():
  try:
    letter = generate_vibed(adj=flask.request.args.get('adj'),
                            extra=flask.request.args.get('extra'),
                            retro=flask.request.args.get('retro') == '1')
  except (anthropic.APIError, UnfinishedLetterError):
    app.logger.exception('Could not generate a vibed letter')
    return flask.jsonify({'error': 'Could not generate a letter'}), 503
  return flask.jsonify({'letter': letter})


@app.route('/api/v5-letter')
def v5_letter():
  try:
    letter, model = generate_v5(adj=flask.request.args.get('adj'),
                                extra=flask.request.args.get('extra'))
  except OutOfMoneyError:
    app.logger.exception('OpenRouter spending limit reached')
    return flask.jsonify({
        'error': "The ghostwriters have spent this month's allowance. "
                 "They'll be back next month."
    }), 503
  except NoLetterError:
    app.logger.exception('Could not generate a v5 letter')
    return flask.jsonify({
        'error': 'None of the ghostwriters are answering. '
                 'Please try again in a moment.'
    }), 503
  return flask.jsonify({
      'letter': letter,
      'author': {'name': model.name, 'bio': model.bio},
  })


@app.route('/api/favorite', methods=['POST'])
def favorite():
  data = flask.request.get_json()
  if 'letter' not in data:
    flask.abort(400)

  favorite_id = db.insert_favorite(db.connect(), data['letter'],
                                   data.get('author'))
  return flask.jsonify({'id': favorite_id})


@app.route('/api/unfavorite', methods=['POST'])
def unfavorite():
  data = flask.request.get_json()
  if 'id' not in data:
    flask.abort(400)

  db.delete_favorite(db.connect(), data['id'])
  return ('', 204)


@app.route('/api/favorites')
def get_favorites():
  return flask.jsonify({'favorites': db.get_favorites(db.connect())})


@app.route('/search')
def search():
  return flask.render_template('search.html')


@app.route('/api/search')
def api_search():
  args = flask.request.args
  total, results = search_letters(
      list(DATABASE.values()),
      args.get('q', ''),
      oldest_first=args.get('sort') == 'oldest',
      offset=max(args.get('offset', 0, type=int), 0),
      limit=SEARCH_PAGE_SIZE)
  return flask.jsonify({'total': total, 'letters': results})


@app.route('/api/ingest', methods=['POST'])
def ingest():
  # The password gate lets this path through, so it needs its own check.
  given = flask.request.headers.get('Authorization', '')
  if not secret_matches(given.removeprefix('Bearer '),
                        app.config['INGEST_TOKEN']):
    flask.abort(401)

  raw_emails = flask.request.get_json()['messages']
  parsed = [
      parse_letter(email.message_from_bytes(base64.b64decode(raw)))
      for raw in raw_emails
  ]
  letters = [letter for letter in parsed if letter is not None]
  return flask.jsonify({
      'received': len(raw_emails),
      'letters': len(letters),
      'added': add_letters(letters),
  })


