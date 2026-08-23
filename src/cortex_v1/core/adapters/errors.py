"""Adapter-layer exception taxonomy.

All psutil or mechanism-specific exceptions must be caught by the adapter
and translated into one of these three domain exceptions. Observers only
catch these exceptions (plus a final fallback for unexpected errors), ensuring
zero leakage of mechanism details like psutil into the observer layer.
"""

class AdapterError(Exception):
    """Base class for all adapter-layer exceptions."""
    def __init__(self, message: str, error_code: str):
        super().__init__(message)
        self.error_code = error_code


class CapabilityUnavailableError(AdapterError):
    """Raised when a measurement cannot be obtained due to capability limits.

    Examples: access denied, required performance counter absent, elevation required.
    Results in an UNAVAILABLE ObservationStatus.
    """


class MeasurementFailedError(AdapterError):
    """Raised when the backend encounters a definite failure trying to measure.

    Examples: backend OS error, psutil internals failure.
    Results in a FAILED ObservationStatus.
    """


class MeasurementTimeoutError(AdapterError):
    """Raised when the adapter itself times out waiting for the OS.

    Results in a TIMED_OUT ObservationStatus.
    """
    def __init__(self, message: str = "Measurement timed out at the adapter layer"):
        super().__init__(message, "adapter_timeout")
