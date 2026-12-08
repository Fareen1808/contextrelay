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
        return [
            Chunk(f"c{i}", text, [m.id for m in group], count(text))
            for i, group in enumerate(groups, 1)
            for text in ["\n".join(f"{m.role}: {m.content}" for m in group)]
        ]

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
    return model.get_scores(terms(query)).tolist()


@lru_cache(maxsize=2)
def embedding_model(name):
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(name)


@lru_cache(maxsize=2)
def cross_encoder(name):
    from sentence_transformers import CrossEncoder

    return CrossEncoder(name)


def vector_search(texts, query, model_name, directory: Path, namespace, top_k):
    # Initialize PyTorch first to avoid a native OpenMP collision on macOS.
    model = embedding_model(model_name)
    import faiss

    if sys.platform == "darwin":
        faiss.omp_set_num_threads(1)
    directory.mkdir(parents=True, exist_ok=True)
    identity = hashlib.sha256(json.dumps([model_name, texts]).encode()).hexdigest()
    filename = directory / f"{namespace}-{identity}.faiss"
    if filename.exists():
        index = faiss.read_index(str(filename))
    else:
        from langchain_core.documents import Document

        documents = [Document(page_content=text) for text in texts]
        vectors = model.encode([d.page_content for d in documents], normalize_embeddings=True)
        index = faiss.IndexFlatIP(vectors.shape[1])
        index.add(vectors)
        with NamedTemporaryFile(dir=directory, delete=False) as temporary:
            staged = Path(temporary.name)
        try:
            faiss.write_index(index, str(staged))
            staged.replace(filename)
        finally:
            staged.unlink(missing_ok=True)
    vector = model.encode([query], normalize_embeddings=True)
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
