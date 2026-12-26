import os

import dotenv

dotenv.load_dotenv()


def secret(name):
  return os.environ.get(name)
