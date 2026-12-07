"""Example retrieval over question and SQL pairs."""

from __future__ import annotations

import hashlib
import math
import re

import chromadb

TOKEN = re.compile(r"[a-z0-9]+")


def embed(text: str, dimensions: int = 384) -> list[float]:
    vector = [0.0] * dimensions
    tokens = TOKEN.findall(text.lower())
    if not tokens:
        return vector
    for token in tokens:
        digest = hashlib.sha256(token.encode()).digest()
        bucket = int.from_bytes(digest[:4], "big") % dimensions
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vector[bucket] += sign
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]


class HashEmbedder(chromadb.EmbeddingFunction):
    def __call__(self, input):
        return [embed(text) for text in input]

    @staticmethod
    def name() -> str:
        return "hash-bow"


class ExampleIndex:
    def __init__(self, path: str | None = None) -> None:
        self.client = chromadb.PersistentClient(path) if path else chromadb.EphemeralClient()
        self.collection = self.client.get_or_create_collection("examples", embedding_function=HashEmbedder())

    def add(self, rows: list[dict]) -> None:
        if self.collection.count():
            return
        documents = [f"{row['question']} SQL: {row['query']}" for row in rows]
        ids = [f"ex-{index}" for index in range(len(documents))]
        batch = 256
        for start in range(0, len(documents), batch):
            self.collection.add(ids=ids[start : start + batch], documents=documents[start : start + batch])

    def query(self, question: str, k: int = 3) -> list[str]:
        count = min(k, self.collection.count())
        if count == 0:
            return []
        found = self.collection.query(query_texts=[question], n_results=count)
        return list(found["documents"][0])
