"""Application errors that callers can show without leaking internals."""


class ConfigurationError(RuntimeError):
    """Raised when a required setting, such as an API key, is missing."""


class WorkflowError(RuntimeError):
    """Raised when the agent workflow cannot safely continue."""
