import os
from functools import lru_cache

import tiktoken
from tiktoken.load import load_tiktoken_bpe


@lru_cache(maxsize=1)
def encoder():
    local = os.getenv("RELAY_TOKENIZER_FILE")
    if local:
        return tiktoken.Encoding(
            name="relay_cl100k",
            pat_str=r"'(?i:[sdmt]|ll|ve|re)|[^\r\n\p{L}\p{N}]?+\p{L}++|\p{N}{1,3}+| ?[^\s\p{L}\p{N}]++[\r\n]*+|\s++$|\s*[\r\n]|\s+(?!\S)|\s",
            mergeable_ranks=load_tiktoken_bpe(local),
            special_tokens={},
        )
    return tiktoken.get_encoding("cl100k_base")


def count(text):
    return len(encoder().encode_ordinary(text))
