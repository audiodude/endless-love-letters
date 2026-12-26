"""Adds the letters in a Google Takeout .mbox file to search_documents.jsonl."""
import os
import sys

from letters import DATA_DIR, DATABASE, add_letters
from parse_emails import get_letters

if __name__ == '__main__':
  default_path = os.path.join(DATA_DIR, 'daily_love_letters.mbox')
  mbox_path = sys.argv[1] if len(sys.argv) > 1 else default_path
  added = add_letters(get_letters(mbox_path))
  print(f'Added {added} letters, {len(DATABASE)} total')
