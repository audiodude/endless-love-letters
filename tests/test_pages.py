"""Browser tests for each page."""
import re

import pytest
from playwright.sync_api import expect

from conftest import V1_LETTER

SELECTED = re.compile(r'\bselected\b')


def heart(page):
  return page.locator('.heart')


def test_homepage_links_work(page, claude):
  page.goto('/')
  links = page.locator('.link-cont a')
  hrefs = [link.get_attribute('href') for link in links.all()]
  assert len(hrefs) == 5
  for href in hrefs:
    assert page.goto('/' + href.lstrip('/')).ok, href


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


@pytest.mark.parametrize('failure', ['fail_overloaded', 'fail_connection'])
def test_vibed_recovers_from_errors(page, claude, failure):
  getattr(claude, failure)()
  with page.expect_response('**/api/vibed-letter*') as response:
    page.goto('/vibed')
  assert response.value.status == 503
  expect(page.locator('.letter')).to_contain_text('taking a short break')
  expect(heart(page)).to_be_hidden()

  claude.error = None
  page.get_by_role('button').click()
  expect(page.locator('.letter')).to_have_text(claude.reply,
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


def test_search(page):
  page.goto('/search')
  page.locator('.search-input').fill('PANCAKES')
  page.get_by_role('button').click()
  expect(page.locator('.letter')).to_have_count(1)
  expect(page.locator('.letter')).to_contain_text('I love your pancakes.')

  page.locator('.search-input').fill('love')
  page.get_by_role('button').click()
  expect(page.locator('.letter')).to_have_count(2)

  page.locator('.search-input').fill('no such letter')
  page.get_by_role('button').click()
  expect(page.locator('.letter')).to_have_count(0)
