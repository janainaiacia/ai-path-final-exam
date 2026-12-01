"""Read RecipeNLG from Hugging Face, row by row.

The loader reads the Parquet copy that Hugging Face makes of the dataset. It has
the same rows and columns as RecipeNLG.csv, but it is about half the size.
The files are read in small groups of rows over the network. Nothing is saved on disk.
"""

from collections.abc import Iterator

import pyarrow.parquet as pq
from huggingface_hub import HfFileSystem

PARQUET_FILES = "datasets/Mahimas/recipenlg@refs%2Fconvert%2Fparquet/default/train/*.parquet"


def read_rows() -> Iterator[dict]:
    fs = HfFileSystem()
    for path in sorted(fs.glob(PARQUET_FILES)):
        with fs.open(path) as file:
            for batch in pq.ParquetFile(file).iter_batches(batch_size=1000):
                yield from batch.to_pylist()
