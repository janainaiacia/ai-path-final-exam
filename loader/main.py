"""Start the loader: `python main.py`. Docker Compose runs it after Flyway."""

import logging
import os
import sys

import psycopg

from dataset import read_rows
from common.embedder import AuthError, EmbeddingError, OpenRouterEmbedder
from load import Settings, run


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = Settings(
        recipe_limit=int(os.environ.get("RECIPE_LIMIT", 200_000)),
        sample_every=int(os.environ.get("SAMPLE_EVERY", 8)),
        embed_concurrency=int(os.environ.get("EMBED_CONCURRENCY", 6)),
    )
    try:
        with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
            # The key is checked on the first embedding, so a start with all recipes stored
            # does not need it.
            embedder = OpenRouterEmbedder(os.environ.get("OPENROUTER_API_KEY", ""))
            run(conn, read_rows, embedder.embed, settings)
    except (AuthError, EmbeddingError) as error:
        logging.error("The load stopped: %s", error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
