import base64
import hashlib
import os
from pathlib import Path
from functools import lru_cache

import tiktoken


@lru_cache(maxsize=1)
def encoder():
    local = os.getenv("RELAY_TOKENIZER_FILE")
    if local:
        source = Path(local).read_bytes()
        if hashlib.sha256(source).hexdigest() != "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7":
            raise ValueError("Invalid cl100k_base tokenizer asset")
        ranks = {base64.b64decode(token): int(rank) for token, rank in map(bytes.split, source.splitlines())}
        return tiktoken.Encoding(
            name="relay_cl100k",
            pat_str=r"'(?i:[sdmt]|ll|ve|re)|[^\r\n\p{L}\p{N}]?+\p{L}++|\p{N}{1,3}+| ?[^\s\p{L}\p{N}]++[\r\n]*+|\s++$|\s*[\r\n]|\s+(?!\S)|\s",
            mergeable_ranks=ranks,
            special_tokens={},
        )
    return tiktoken.get_encoding("cl100k_base")


def count(text):
    return len(encoder().encode_ordinary(text))
