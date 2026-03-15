"""Exceptions for the SAP integrator library."""


class SAPIntegratorError(Exception):
    """Base class for all SAP integrator errors."""


class SAPConnectionError(SAPIntegratorError):
    """Raised when a network-level error prevents connecting to SAP."""


class SAPAuthError(SAPIntegratorError):
    """Raised when authentication or authorization fails."""


class SAPRequestError(SAPIntegratorError):
    """Raised when SAP returns an unexpected HTTP error response."""


class SAPNotFoundError(SAPRequestError):
    """Raised when the requested SAP resource does not exist (404)."""


class SAPValidationError(SAPIntegratorError):
    """Raised when input data fails validation before being sent to SAP."""
