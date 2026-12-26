"""Browser tests for each page."""
import re

import pytest
from playwright.sync_api import expect

from conftest import V1_LETTER, make_doc
import letters

SELECTED = re.compile(r'\bselected\b')


def heart(page):
  return page.locator('.heart')


def test_homepage_links_work(page, claude, openrouter):
  page.goto('/')
  links = page.locator('.link-cont a')
  hrefs = [link.get_attribute('href') for link in links.all()]
  assert len(hrefs) == 6
  for href in hrefs:
    assert page.goto('/' + href.lstrip('/')).ok, href


@pytest.mark.parametrize('path', ['/', '/v1', '/v2', '/vibed', '/v5',
                                  '/favorites', '/search'])
def test_static_files_are_versioned(page, claude, openrouter, path):
  requested = []
  page.on('response', lambda r: requested.append(r) if '/static/' in r.url
          else None)
  page.goto(path)
  page.wait_for_load_state('networkidle')
  assert requested
  for response in requested:
    assert response.ok, response.url
    assert re.search(r'\?v=[0-9a-f]{12}$', response.url), response.url


def test_homepage_strikes_out_v2(page):
  page.goto('/')
  expect(page.locator('s')).to_have_text(re.compile('Love Letters v2'))


def test_v1_favorite_and_unfavorite(page):
  page.goto('/v1')
  expect(page.locator('.letter')).to_have_text(V1_LETTER, use_inner_text=True)
  expect(heart(page)).not_to_have_class(SELECTED)

  with page.expect_response('**/api/favorite'):
    heart(page).click()
  page.reload()
  expect(heart(page)).to_have_class(SELECTED)

  with page.expect_response('**/api/unfavorite'):
    heart(page).click()
  page.reload()
  expect(page.locator('.letter')).to_be_visible()
  expect(heart(page)).not_to_have_class(SELECTED)


def test_v2_shows_eulogy(page):
  page.goto('/v2')
  expect(page.locator('.letter')).to_contain_text('this is a eulogy for v2')


def test_vibed_shows_page_while_letter_is_written(page, claude):
  claude.hold()
  page.goto('/vibed')
  expect(page.get_by_alt_text('Writing your letter')).to_be_visible()
  expect(page.get_by_role('button')).to_be_disabled()
  expect(heart(page)).to_be_hidden()

  claude.release()
  expect(page.locator('.letter')).to_have_text(claude.reply,
                                               use_inner_text=True)
  expect(page.get_by_alt_text('Writing your letter')).to_have_count(0)
  expect(page.get_by_role('button')).to_be_enabled()
  expect(heart(page)).to_be_visible()


def test_vibed_shows_letter_as_plain_text(page, claude):
  claude.reply = 'I <b>love</b> you & {{ this }} ${ that }'
  page.goto('/vibed')
  expect(page.locator('.letter')).to_have_text(claude.reply)


def test_vibed_uses_options_from_url(page, claude):
  page.goto('/vibed?adj=poetic&extra=as+an+apology&retro=1')
  expect(page.locator('.letter')).to_be_visible()
  expect(page.locator('[name=adj]')).to_have_value('poetic')
  expect(page.locator('[name=extra]')).to_have_value('as an apology')
  expect(page.locator('[name=retro]')).to_be_checked()
  assert 'Tone/style' in claude.prompts[0]
  assert 'Voice/format' in claude.prompts[0]
  assert 'Retro mode is ON' in claude.prompts[0]


def test_vibed_writes_another_without_reloading(page, claude):
  page.goto('/vibed')
  expect(page.locator('.letter')).to_be_visible()
  with page.expect_response('**/api/favorite'):
    heart(page).click()
  expect(heart(page)).to_have_class(SELECTED)
  page.evaluate('window.notReloaded = true')

  claude.reply = 'A second letter'
  page.locator('[name=adj]').select_option('funny')
  page.locator('[name=extra]').select_option('as a poem')
  page.locator('[name=retro]').check()
  page.get_by_role('button').click()

  expect(page.locator('.letter')).to_have_text('A second letter')
  expect(page).to_have_url(re.compile(r'\?adj=funny&extra=as\+a\+poem&retro=1$'))
  expect(page.locator('[name=adj]')).to_have_value('funny')
  expect(heart(page)).not_to_have_class(SELECTED)
  assert page.evaluate('window.notReloaded')
  assert len(claude.prompts) == 2
  assert 'Retro mode is ON' in claude.prompts[1]


@pytest.mark.parametrize('failure', ['fail_overloaded', 'fail_connection',
                                     'fail_refusal'])
def test_vibed_recovers_from_errors(page, claude, failure):
  getattr(claude, failure)()
  with page.expect_response('**/api/vibed-letter*') as response:
    page.goto('/vibed')
  assert response.value.status == 503
  expect(page.locator('.letter')).to_contain_text('taking a short break')
  expect(heart(page)).to_be_hidden()

  claude.recover()
  page.get_by_role('button').click()
  expect(page.locator('.letter')).to_have_text(claude.reply,
                                               use_inner_text=True)


def test_v5_shows_letter_and_author(page, openrouter):
  page.goto('/v5?adj=goofy&extra=as+an+apology')
  expect(page.locator('.letter pre')).to_have_text(openrouter.reply,
                                                   use_inner_text=True)
  expect(page.locator('.author')).to_have_text(
      'Written by Cydonia 24B. '
      'A hobbyist storytelling model. Shouts when excited.')
  expect(page.locator('[name=adj]')).to_have_value('goofy')
  expect(page.locator('[name=extra]')).to_have_value('as an apology')
  prompt = openrouter.requests[0]['messages'][1]['content']
  assert 'a goofy love letter from Travis, as an apology, that' in prompt


def test_v5_writes_another_without_reloading(page, openrouter):
  page.goto('/v5')
  expect(page.locator('.letter pre')).to_be_visible()
  page.evaluate('window.notReloaded = true')
  openrouter.reply = 'I <b>can\'t</b> fulfill {{ your }} request.'
  page.locator('[name=adj]').select_option('trippy')
  page.get_by_role('button').click()
  expect(page.locator('.letter pre')).to_have_text(openrouter.reply)
  expect(page).to_have_url(
      re.compile(r'\?adj=trippy&extra=with\+all\+the\+trimmings$'))
  assert page.evaluate('window.notReloaded')


def test_v5_favorite_remembers_author(page, openrouter):
  page.goto('/v5')
  with page.expect_response('**/api/favorite'):
    heart(page).click()
  expect(heart(page)).to_have_class(SELECTED)

  page.goto('/favorites')
  author = page.locator('.author')
  expect(author).to_have_text('Written by Cydonia 24B')
  # Still there after changing your mind twice
  with page.expect_response('**/api/unfavorite'):
    heart(page).click()
  with page.expect_response('**/api/favorite'):
    heart(page).click()
  page.reload()
  expect(author).to_have_text('Written by Cydonia 24B')


def test_v5_explains_failures_and_recovers(page, openrouter):
  openrouter.respond_to_all(openrouter.failure(429))
  page.goto('/v5')
  expect(page.locator('.letter')).to_contain_text(
      'None of the ghostwriters are answering')
  expect(page.locator('.author')).to_have_count(0)
  expect(heart(page)).to_be_hidden()

  openrouter.respond_to_all(
      openrouter.failure(403, 'Key limit exceeded (monthly limit)'))
  page.get_by_role('button').click()
  expect(page.locator('.letter')).to_contain_text("spent this month's allowance")

  openrouter.responses = {}
  page.get_by_role('button').click()
  expect(page.locator('.letter pre')).to_have_text(openrouter.reply,
                                                   use_inner_text=True)


def test_favorites_are_shared_between_browsers(page, browser, base_url, claude):
  page.goto('/vibed')
  expect(page.locator('.letter')).to_be_visible()
  with page.expect_response('**/api/favorite'):
    heart(page).click()

  other = browser.new_context(base_url=base_url).new_page()
  other.goto('/favorites')
  expect(other.locator('.letter')).to_have_text(claude.reply,
                                                use_inner_text=True)

  # Remove it, change your mind, then remove it for good
  with other.expect_response('**/api/unfavorite'):
    heart(other).click()
  expect(heart(other)).not_to_have_class(SELECTED)
  with other.expect_response('**/api/favorite'):
    heart(other).click()
  expect(heart(other)).to_have_class(SELECTED)
  with other.expect_response('**/api/unfavorite'):
    heart(other).click()

  page.goto('/favorites')
  page.wait_for_load_state('networkidle')
  expect(page.locator('.letter')).to_have_count(0)
  other.context.close()


def search_for(page, query):
  page.locator('.search-input').fill(query)
  page.locator('.search-input').press('Enter')


def test_search_shows_matching_letter(page):
  page.goto('/search')
  expect(page.locator('.search-status')).to_have_count(0)
  search_for(page, 'PANCAKES your')
  expect(page.locator('.search-status')).to_have_text('1 letter')
  expect(page.locator('.letter-info')).to_have_text('#1 · March 1, 2020')
  expect(page.locator('.letter')).to_have_text(
      letters.DATABASE['<1@test>']['letter'], use_inner_text=True)
  expect(page.locator('.highlight')).to_have_text(['your', 'pancakes'])


def test_search_without_results(page):
  page.goto('/search')
  search_for(page, 'narwhal')
  expect(page.locator('.search-status')).to_have_text(
      'No letters match “narwhal”')
  expect(page.locator('.letter')).to_have_count(0)


def test_search_sort_order(page):
  page.goto('/search')
  search_for(page, 'love')
  info = page.locator('.letter-info')
  expect(info).to_have_text(['#199B · July 4, 2024', '#1 · March 1, 2020'])
  page.locator('[name=sort]').select_option('oldest')
  expect(info).to_have_text(['#1 · March 1, 2020', '#199B · July 4, 2024'])


def test_search_loads_more(page):
  for i in range(45):
    doc = make_doc(f'<otter{i}>', f'2021-01-01T00:{i:02}:00', f'#{i}',
                   f'Otter {i}.')
    letters.DATABASE[doc['id']] = doc
  page.goto('/search')
  search_for(page, 'otter')
  more = page.get_by_role('button', name='Load more')
  expect(page.locator('.search-status')).to_have_text('45 letters')
  expect(page.locator('.letter')).to_have_count(20)

  # Typing something new doesn't change which results get loaded
  page.locator('.search-input').fill('love')
  more.click()
  expect(page.locator('.letter')).to_have_count(40)
  more.click()
  expect(page.locator('.letter')).to_have_count(45)
  expect(more).to_have_count(0)
  shown = page.locator('.letter-info').all_inner_texts()
  assert [s.split(' ')[0] for s in shown] == [f'#{i}' for i in range(44, -1, -1)]


def test_search_shows_errors(page):
  page.goto('/search')
  page.route('**/api/search*', lambda route: route.fulfill(status=500))
  search_for(page, 'love')
  expect(page.locator('.search-status')).to_have_text(
      'Something went wrong. Please try again.')
  page.unroute('**/api/search*')
  search_for(page, 'love')
  expect(page.locator('.search-status')).to_have_text('2 letters')
