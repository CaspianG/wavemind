from copy import copy
from functools import lru_cache

from wavemind.encoders import HashingTextEncoder


def cache_encoder(encoder, texts, batch_cache):
    if type(encoder) is not HashingTextEncoder:
        return batch_cache(encoder, texts)
    # Retrieval chooses its confidence policy from the actual backend class.
    # Memoize this run's instance without changing the backend or the caller's encoder.
    cached = copy(encoder)
    cached.encode_vector = lru_cache(maxsize=None)(encoder.encode_vector)
    for text in dict.fromkeys(texts):
        cached.encode_vector(text)
    return cached
