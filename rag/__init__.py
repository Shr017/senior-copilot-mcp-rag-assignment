"""Document retrieval for the operations copilot.

The package has two halves. ``rag.ingestion`` reads the plant documents,
splits them into passages and writes them to a vector index.
``rag.retrieval`` answers a query with the passages that support it, a
confidence level and a citation for each passage.
"""
