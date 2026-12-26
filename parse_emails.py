from email.header import decode_header, make_header
from email.utils import parsedate_to_datetime
import mailbox
import re

import bs4

# Replies ("Re: ...") aren't letters. Forwards are: some letters only ever
# reached Abby as a forward.
RE_SUBJECT = re.compile(r'(?:fwd:\s*)?daily love letter(.*)',
                        re.IGNORECASE | re.DOTALL)

BLOCK_TAGS = {
    'blockquote', 'div', 'h1', 'h2', 'h3', 'li', 'ol', 'p', 'table', 'tr', 'ul'
}


def _body_text(root):
  """Text of an HTML tree, one line per block element or <br>."""
  lines = []
  current = []

  def end_line(keep_blank=False):
    line = ' '.join(''.join(current).split())
    if line or keep_blank:
      lines.append(line)
    current.clear()

  def walk(node):
    for child in node.children:
      if isinstance(child, bs4.element.PreformattedString):
        continue  # Comments, doctypes
      if isinstance(child, bs4.NavigableString):
        current.append(child)
      elif child.name == 'br':
        end_line(keep_blank=True)
      elif child.name in ('head', 'script', 'style'):
        continue
      elif child.name in BLOCK_TAGS:
        end_line()
        walk(child)
        end_line()
      else:
        walk(child)

  walk(root)
  end_line()
  return re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip()


def get_html_text(html):
  root = bs4.BeautifulSoup(html, 'lxml')
  # The "Forwarded message From: ..." header, or "On <date> X wrote:"
  for header in root.select('.gmail_attr'):
    header.extract()

  quotes = [quote.extract() for quote in root.select('.gmail_quote')]
  text = _body_text(root)
  if not text and quotes:
    # Nothing but a forwarded letter
    text = _body_text(quotes[0])
  return text


def parse_letter(msg):
  """Returns the letter in msg as a dict, or None if it isn't a love letter."""
  subject = str(make_header(decode_header(msg.get('Subject') or '')))
  match = RE_SUBJECT.match(subject.strip())
  if not match:
    return None

  for part in msg.walk():
    if part.get_content_type() == 'text/html':
      text = get_html_text(part.get_payload(decode=True))
      if not text:
        return None
      # The time where it was sent from, so the day is the one Travis meant
      date = parsedate_to_datetime(msg['Date']).replace(tzinfo=None)
      return {
          'id': msg['Message-ID'].strip(),
          'date': date.isoformat(),
          # As written, because not all are plain numbers: "#199B", "#1 & #2"
          'number': ' '.join(match.group(1).split()),
          'letter': text,
      }
  return None


def get_letters(mbox_path):
  parsed = (parse_letter(msg) for msg in mailbox.mbox(mbox_path))
  return [letter for letter in parsed if letter is not None]
