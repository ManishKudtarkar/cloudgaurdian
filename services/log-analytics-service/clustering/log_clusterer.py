"""
LogClusterer: Groups similar log messages using TF-IDF vectorisation
followed by either KMeans (for large batches) or DBSCAN (for small/noisy
batches where cluster count is unknown).

Cluster centroids and the fitted vectoriser are held in memory so that
predict_cluster() works without re-fitting the whole model.
"""

import logging
import threading
import hashlib
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.cluster import KMeans, DBSCAN
from sklearn.preprocessing import normalize
from sklearn.metrics.pairwise import cosine_similarity

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
_MIN_LOGS_FOR_KMEANS = 10   # below this, use DBSCAN or trivial single-cluster
_DEFAULT_MAX_CLUSTERS = 20  # cap for KMeans k
_DBSCAN_EPS = 0.35          # cosine-distance threshold for DBSCAN
_DBSCAN_MIN_SAMPLES = 2


class LogClusterer:
    """
    Clusters log messages by semantic similarity.

    Usage:
        clusterer = LogClusterer()
        clusterer.fit_cluster(log_messages)        # list[str]
        cluster_id = clusterer.predict_cluster(msg)
        summary    = clusterer.get_cluster_summary(cluster_id)
        clusterer.update_clusters(new_messages)    # incremental update
    """

    def __init__(self, max_clusters: int = _DEFAULT_MAX_CLUSTERS) -> None:
        self._max_clusters = max_clusters
        self._lock = threading.RLock()

        # State — populated by fit_cluster()
        self._vectorizer: TfidfVectorizer | None = None
        self._centroids: np.ndarray | None = None   # shape (n_clusters, n_features)
        self._cluster_labels: list[int] = []        # label per training log
        self._training_logs: list[str] = []         # raw messages used for fitting
        self._cluster_meta: dict[int, dict[str, Any]] = {}  # per-cluster summaries
        self._is_fitted: bool = False
        self._algorithm: str = "none"

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def fit_cluster(self, logs: list[str]) -> dict[str, Any]:
        """
        Fit the clustering model on *logs* (list of message strings).
        Returns a summary dict with n_clusters, algorithm, and per-cluster sizes.
        """
        if not logs:
            logger.warning("LogClusterer.fit_cluster called with empty list")
            return {"n_clusters": 0, "algorithm": "none", "clusters": {}}

        # Deduplicate while preserving order for reproducibility
        seen: set[str] = set()
        unique_logs: list[str] = []
        for log in logs:
            h = hashlib.md5(log.encode(), usedforsecurity=False).hexdigest()
            if h not in seen:
                seen.add(h)
                unique_logs.append(log)

        with self._lock:
            self._training_logs = unique_logs
            vectorizer, matrix = self._vectorize(unique_logs)
            self._vectorizer = vectorizer

            n = len(unique_logs)
            if n < 2:
                labels = [0] * n
                algorithm = "trivial"
            elif n < _MIN_LOGS_FOR_KMEANS:
                labels, algorithm = self._dbscan_cluster(matrix)
            else:
                labels, algorithm = self._kmeans_cluster(matrix, n)

            self._cluster_labels = labels
            self._algorithm = algorithm
            self._centroids = self._compute_centroids(matrix, labels)
            self._cluster_meta = self._build_cluster_meta(unique_logs, labels)
            self._is_fitted = True

            n_clusters = len(self._cluster_meta)
            logger.info(
                "LogClusterer fitted: %d logs → %d clusters (%s)",
                len(unique_logs),
                n_clusters,
                algorithm,
            )
            return {
                "n_clusters": n_clusters,
                "algorithm": algorithm,
                "n_logs": len(unique_logs),
                "clusters": {
                    cid: {"size": meta["size"], "sample": meta["sample"]}
                    for cid, meta in self._cluster_meta.items()
                },
            }

    def predict_cluster(self, log: str) -> int:
        """
        Return the cluster ID most similar to *log*.
        Returns -1 if the model has not been fitted yet.
        """
        if not self._is_fitted or self._vectorizer is None or self._centroids is None:
            logger.debug("predict_cluster called before fit_cluster")
            return -1

        with self._lock:
            vec = self._vectorizer.transform([log])
            vec_norm = normalize(vec)
            sims = cosine_similarity(vec_norm, self._centroids)
            return int(np.argmax(sims))

    def get_cluster_summary(self, cluster_id: int) -> dict[str, Any]:
        """
        Return metadata for a specific cluster.
        Returns an empty dict if the cluster_id doesn't exist.
        """
        with self._lock:
            return dict(self._cluster_meta.get(cluster_id, {}))

    def update_clusters(self, new_logs: list[str]) -> dict[str, Any]:
        """
        Incrementally extend the training corpus and re-fit the model.
        This is an online-style update: old + new logs are re-clustered together.
        """
        with self._lock:
            combined = list(self._training_logs) + list(new_logs)
        return self.fit_cluster(combined)

    def get_all_summaries(self) -> dict[int, dict[str, Any]]:
        """Return a snapshot of all cluster summaries."""
        with self._lock:
            return {cid: dict(meta) for cid, meta in self._cluster_meta.items()}

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _vectorize(logs: list[str]) -> tuple[TfidfVectorizer, np.ndarray]:
        """Build a TF-IDF matrix from log messages.  Returns (vectorizer, matrix)."""
        vectorizer = TfidfVectorizer(
            max_features=5000,
            stop_words="english",
            ngram_range=(1, 2),
            # Treat hex IDs, numbers, and UUIDs as the same token
            token_pattern=r"(?u)\b[a-zA-Z_][a-zA-Z0-9_]{2,}\b",
            sublinear_tf=True,
        )
        matrix = vectorizer.fit_transform(logs)
        return vectorizer, normalize(matrix)  # type: ignore[return-value]

    def _kmeans_cluster(
        self, matrix: np.ndarray, n: int
    ) -> tuple[list[int], str]:
        """Cluster using KMeans; k chosen by a simple elbow heuristic."""
        k = min(self._max_clusters, max(2, int(np.sqrt(n / 2))))
        model = KMeans(n_clusters=k, n_init=10, random_state=42, max_iter=300)
        labels = model.fit_predict(matrix).tolist()
        return labels, "kmeans"

    @staticmethod
    def _dbscan_cluster(matrix: np.ndarray) -> tuple[list[int], str]:
        """Cluster using DBSCAN with cosine distance."""
        model = DBSCAN(
            eps=_DBSCAN_EPS,
            min_samples=_DBSCAN_MIN_SAMPLES,
            metric="cosine",
            algorithm="brute",
            n_jobs=-1,
        )
        raw_labels = model.fit_predict(matrix).tolist()

        # Re-number noise points (-1) as unique individual clusters
        next_label = max(raw_labels) + 1
        labels = []
        for lbl in raw_labels:
            if lbl == -1:
                labels.append(next_label)
                next_label += 1
            else:
                labels.append(lbl)
        return labels, "dbscan"

    @staticmethod
    def _compute_centroids(matrix: np.ndarray, labels: list[int]) -> np.ndarray:
        """Compute per-cluster mean vectors (centroids) from the TF-IDF matrix."""
        unique_labels = sorted(set(labels))
        centroids = []
        arr = matrix.toarray() if hasattr(matrix, "toarray") else matrix
        for lbl in unique_labels:
            mask = [i for i, l in enumerate(labels) if l == lbl]
            centroid = arr[mask].mean(axis=0)
            centroids.append(centroid)
        return np.array(centroids)

    @staticmethod
    def _build_cluster_meta(
        logs: list[str], labels: list[int]
    ) -> dict[int, dict[str, Any]]:
        """Build a per-cluster summary dict."""
        clusters: dict[int, list[str]] = {}
        for log, lbl in zip(logs, labels):
            clusters.setdefault(lbl, []).append(log)

        meta: dict[int, dict[str, Any]] = {}
        for cid, members in clusters.items():
            # Pick the shortest message as the representative sample
            sample = min(members, key=len)
            meta[cid] = {
                "cluster_id": cid,
                "size": len(members),
                "sample": sample[:200],  # Trim long samples
                "members": members[:50],  # Keep up to 50 examples
            }
        return meta
