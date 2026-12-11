"""Fake messaging provider. It runs as its own compose service: `python -m provider`."""

import logging

from .config import ProviderConfig
from .server import FakeProviderServer

PORT = 8080

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    FakeProviderServer(("0.0.0.0", PORT), ProviderConfig.from_env()).serve_forever()
