"""Custom exception types for harness runtime failures."""


class HarnessError(Exception):
    """Base class for harness-specific failures."""


class ConfigurationError(HarnessError):
    """Raised when the CLI or selected evaluators are misconfigured."""


class DatasetValidationError(HarnessError):
    """Raised when the input JSONL file is malformed."""


class EndpointInvocationError(HarnessError):
    """Raised when the model endpoint cannot be called successfully."""


class EvaluatorError(HarnessError):
    """Raised when an evaluator cannot score a response."""
