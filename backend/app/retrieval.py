import hashlib
import json
import math
import re
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile

from rank_bm25 import BM25Okapi

from .ingest import Message
from .tokens import count, encoder

QUERY_STOP = set("a an the for of to and in is on with from please continue next current".split())


@dataclass
class Chunk:
    id: str
    text: str
    sources: list[str]
    tokens: int


def chunks(messages: list[Message], mode, size, overlap):
    if mode == "turn":
        groups = []
        current = []
        for message in messages:
            if current and message.role == "user":
                groups.append(current)
                current = []
            current.append(message)
        if current:
            groups.append(current)
        result = []
        for group in groups:
            text = "\n".join(f"{m.role}: {m.content}" for m in group)
            if count(text) <= size:
                result.append((text, [message.id for message in group]))
                continue
            # Long turns keep their ordering and source spans, with overlapping windows
            # instead of one embedding that silently drops the latter part of the turn.
            window_overlap = min(overlap, size // 4)
            result.extend((chunk.text, chunk.sources) for chunk in chunks(group, "sliding", size, window_overlap))
        return [Chunk(f"c{i}", text, ids, count(text)) for i, (text, ids) in enumerate(result, 1)]

    codec = encoder()
    stream = []
    spans = []
    for message in messages:
        start = len(stream)
        stream.extend(codec.encode_ordinary(f"\n{message.role}: {message.content}"))
        spans.append((start, len(stream), message.id))
    step = size - overlap if mode == "sliding" else size
    result = []
    for start in range(0, len(stream), step):
        end = min(start + size, len(stream))
        text = codec.decode(stream[start:end])
        sources = [key for left, right, key in spans if left < end and right > start]
        result.append(Chunk(f"c{len(result)+1}", text, sources, count(text)))
        if end == len(stream):
            break
    return result


def terms(text):
    return re.findall(r"[\w]+(?:[./-][\w]+)*", text.casefold())


def keyword_scores(texts, query):
    corpus = [terms(text) or [""] for text in texts]
    if not corpus:
        return []
    model = BM25Okapi(corpus)
    for term, value in model.idf.items():
        if value <= 0:
            frequency = sum(term in document for document in model.doc_freqs)
            model.idf[term] = math.log1p((len(corpus) - frequency + 0.5) / (frequency + 0.5))
    words = list(dict.fromkeys(terms(query)))
    informative = [word for word in words if word not in QUERY_STOP]
    return model.get_scores(informative or words).tolist()


@lru_cache(maxsize=2)
def embedding_model(name):
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(name)


@lru_cache(maxsize=2)
def cross_encoder(name):
    from sentence_transformers import CrossEncoder

    return CrossEncoder(name)


def embedding_vectors(model, texts):
    """Cover the entire text in the encoder's own token space, then pool by item."""
    import numpy as np

    tokenizer = model.tokenizer
    width = max(1, model.max_seq_length - tokenizer.num_special_tokens_to_add(pair=False) - 8)
    stride = max(1, width - min(24, width // 5))
    starts = []
    pieces = []
    for text in texts:
        if tokenizer.is_fast:
            offsets = tokenizer(text, add_special_tokens=False, truncation=False, verbose=False,
                                return_offsets_mapping=True)["offset_mapping"]
            if len(offsets) <= width:
                windows = [text]
            else:
                windows = [text[offsets[i][0]:offsets[min(i + width, len(offsets)) - 1][1]]
                           for i in range(0, len(offsets), stride)]
        else:
            ids = tokenizer.encode(text, add_special_tokens=False, truncation=False, verbose=False)
            windows = [text] if len(ids) <= width else [
                tokenizer.decode(ids[i:i + width], skip_special_tokens=True) for i in range(0, len(ids), stride)
            ]
        starts.append(len(pieces))
        pieces.extend(windows)
    vectors = model.encode(pieces, normalize_embeddings=True)
    ends = [*starts[1:], len(pieces)]
    pooled = np.array([vectors[left:right].mean(axis=0) for left, right in zip(starts, ends, strict=True)],
                      dtype=np.float32)
    norms = np.linalg.norm(pooled, axis=1, keepdims=True)
    return pooled / np.maximum(norms, 1e-12)


def vector_search(texts, query, model_name, directory: Path, namespace, top_k):
    onnx = model_name == "onnx-minilm-l6-v2"
    if onnx:
        from .onnx_embeddings import model as onnx_model

        model = onnx_model()
        encode = model.encode
    else:
        # Initialize PyTorch first to avoid a native OpenMP collision on macOS.
        model = embedding_model(model_name)

        def encode(items):
            return embedding_vectors(model, items)

    import faiss

    if onnx or sys.platform == "darwin":
        faiss.omp_set_num_threads(1)
    directory.mkdir(parents=True, exist_ok=True)
    identity = hashlib.sha256(json.dumps(["windowed-v1", model_name, model.max_seq_length, texts]).encode()).hexdigest()
    filename = directory / f"{namespace}-{identity}.faiss"
    if filename.exists():
        index = faiss.read_index(str(filename))
    else:
        vectors = encode(texts)
        index = faiss.IndexFlatIP(vectors.shape[1])
        index.add(vectors)
        with NamedTemporaryFile(dir=directory, delete=False) as temporary:
            staged = Path(temporary.name)
        try:
            faiss.write_index(index, str(staged))
            staged.replace(filename)
        finally:
            staged.unlink(missing_ok=True)
    vector = encode([query])
    scores, ids = index.search(vector, min(top_k, len(texts)))
    return {int(i): float(score) for i, score in zip(ids[0], scores[0]) if i >= 0}, index


def retrieve(texts, query, strategy, model, directory, namespace, top_k, reranker=""):
    if not texts:
        return [], None
    keyword = keyword_scores(texts, query) if strategy != "vector" else [0] * len(texts)
    lexical = sorted((i for i, score in enumerate(keyword) if score > 0), key=lambda i: -keyword[i])[:top_k]
    semantic, index = {}, None
    if strategy != "bm25":
        semantic, index = vector_search(texts, query, model, directory, namespace, top_k)
    fused = {}
    for ranking in (lexical, semantic):
        for rank, i in enumerate(ranking, 1):
            fused[i] = fused.get(i, 0) + 1 / (60 + rank)
    ranked = sorted(fused, key=lambda i: (-fused[i], i))
    if strategy == "rerank" and ranked:
        values = cross_encoder(reranker).predict([(query, texts[i]) for i in ranked])
        ranked = [i for _, i in sorted(zip(values.tolist(), ranked), key=lambda pair: -pair[0])]
    return [
        {"index": i, "rank": rank, "bm25": keyword[i], "cosine": semantic.get(i), "rrf": fused[i]}
        for rank, i in enumerate(ranked[:top_k], 1)
    ], index
