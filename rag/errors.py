"""Exception types raised by the document retrieval package.

Callers catch ``RagError`` to handle any failure of the package, or one of the
subclasses when the reaction differs by cause.
"""


class RagError(Exception):
    """Base class for every error raised by the ``rag`` package."""


class DocumentLoadError(RagError):
    """A document could not be read, or its metadata is missing or invalid."""


class EmbeddingError(RagError):
    """The embedding model could not be loaded or could not embed a text."""


class VectorStoreError(RagError):
    """The vector index rejected an operation or could not be reached."""
