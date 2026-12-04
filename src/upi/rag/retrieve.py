
"""TF-IDF retrieval. Vectors are L2-normalised, so the dot product is cosine similarity."""
from __future__ import annotations

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel

from src.upi.rag.docs import Doc


class Retriever:
    def __init__(self, docs: list[Doc]):
        self.docs = docs
        self.vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
        self.matrix = self.vectorizer.fit_transform([d.text for d in docs])

    def search(self, query: str, k: int = 3) -> list[tuple[Doc, float]]:
        scores = linear_kernel(self.vectorizer.transform([query]), self.matrix).ravel()
        top = scores.argsort()[::-1][:k]
        return [(self.docs[i], float(scores[i])) for i in top if scores[i] > 0]
