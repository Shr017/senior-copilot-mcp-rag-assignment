"""Access to an issue tracker: GitHub Issues, or a local store with the same interface."""

from connectors.issues.base import IssueTracker
from connectors.issues.errors import IssueTrackerError
from connectors.issues.models import Issue

__all__ = ["Issue", "IssueTracker", "IssueTrackerError"]
