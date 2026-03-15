"""SAP HTTP client for OData API connectivity."""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urljoin

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from sap_integrator.exceptions import SAPAuthError, SAPConnectionError, SAPRequestError

logger = logging.getLogger(__name__)

_DEFAULT_TIMEOUT = 30
_DEFAULT_MAX_RETRIES = 3


class SAPClient:
    """Low-level HTTP client for SAP OData services.

    Handles authentication (Basic or OAuth), session management, CSRF token
    fetching, and JSON serialization/deserialization for all SAP OData calls.

    Args:
        base_url: Root URL of the SAP system, e.g. ``https://my.sap.host``.
        username: SAP user name (Basic auth).
        password: SAP password (Basic auth).
        client: SAP client/mandant number (default ``"100"``).
        timeout: HTTP timeout in seconds (default ``30``).
        verify_ssl: Whether to verify TLS certificates (default ``True``).
    """

    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        *,
        client: str = "100",
        timeout: int = _DEFAULT_TIMEOUT,
        verify_ssl: bool = True,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._username = username
        self._password = password
        self._client = client
        self._timeout = timeout
        self._verify_ssl = verify_ssl
        self._session = self._build_session()
        self._csrf_token: str | None = None

    # ------------------------------------------------------------------
    # Session setup
    # ------------------------------------------------------------------

    def _build_session(self) -> requests.Session:
        session = requests.Session()
        session.auth = (self._username, self._password)
        session.headers.update(
            {
                "Accept": "application/json",
                "Content-Type": "application/json",
                "sap-client": self._client,
            }
        )
        retry = Retry(
            total=_DEFAULT_MAX_RETRIES,
            backoff_factor=0.5,
            status_forcelist=[500, 502, 503, 504],
            allowed_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        )
        adapter = HTTPAdapter(max_retries=retry)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        return session

    # ------------------------------------------------------------------
    # CSRF token management
    # ------------------------------------------------------------------

    def _fetch_csrf_token(self, service_path: str) -> str:
        """Retrieve a CSRF token from SAP for write operations."""
        url = urljoin(self.base_url + "/", service_path.lstrip("/"))
        try:
            response = self._session.get(
                url,
                headers={"X-CSRF-Token": "Fetch"},
                timeout=self._timeout,
                verify=self._verify_ssl,
            )
        except requests.exceptions.ConnectionError as exc:
            raise SAPConnectionError(str(exc)) from exc
        except requests.exceptions.Timeout as exc:
            raise SAPConnectionError(f"Timeout fetching CSRF token from {url}") from exc

        self._raise_for_status(response)
        token = response.headers.get("X-CSRF-Token", "")
        if not token:
            raise SAPRequestError("SAP did not return a CSRF token")
        return token

    def _ensure_csrf_token(self, service_path: str) -> str:
        if self._csrf_token is None:
            self._csrf_token = self._fetch_csrf_token(service_path)
        return self._csrf_token

    def _invalidate_csrf_token(self) -> None:
        self._csrf_token = None

    # ------------------------------------------------------------------
    # HTTP verbs
    # ------------------------------------------------------------------

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """Perform a GET request and return parsed JSON."""
        url = self._url(path)
        logger.debug("GET %s params=%s", url, params)
        try:
            response = self._session.get(
                url, params=params, timeout=self._timeout, verify=self._verify_ssl
            )
        except requests.exceptions.ConnectionError as exc:
            raise SAPConnectionError(str(exc)) from exc
        except requests.exceptions.Timeout as exc:
            raise SAPConnectionError(f"Timeout on GET {url}") from exc
        self._raise_for_status(response)
        return response.json()

    def post(self, path: str, payload: dict[str, Any], service_path: str = "") -> Any:
        """Perform a POST request (with CSRF token) and return parsed JSON."""
        url = self._url(path)
        token = self._ensure_csrf_token(service_path or path)
        logger.debug("POST %s", url)
        try:
            response = self._session.post(
                url,
                json=payload,
                headers={"X-CSRF-Token": token},
                timeout=self._timeout,
                verify=self._verify_ssl,
            )
        except requests.exceptions.ConnectionError as exc:
            raise SAPConnectionError(str(exc)) from exc
        except requests.exceptions.Timeout as exc:
            raise SAPConnectionError(f"Timeout on POST {url}") from exc
        if response.status_code == 403:
            self._invalidate_csrf_token()
            raise SAPAuthError("CSRF token rejected (403)")
        self._raise_for_status(response)
        return response.json() if response.content else {}

    def patch(self, path: str, payload: dict[str, Any], service_path: str = "") -> None:
        """Perform a PATCH request (with CSRF token)."""
        url = self._url(path)
        token = self._ensure_csrf_token(service_path or path)
        logger.debug("PATCH %s", url)
        try:
            response = self._session.patch(
                url,
                json=payload,
                headers={"X-CSRF-Token": token},
                timeout=self._timeout,
                verify=self._verify_ssl,
            )
        except requests.exceptions.ConnectionError as exc:
            raise SAPConnectionError(str(exc)) from exc
        except requests.exceptions.Timeout as exc:
            raise SAPConnectionError(f"Timeout on PATCH {url}") from exc
        if response.status_code == 403:
            self._invalidate_csrf_token()
            raise SAPAuthError("CSRF token rejected (403)")
        self._raise_for_status(response)

    def delete(self, path: str, service_path: str = "") -> None:
        """Perform a DELETE request (with CSRF token)."""
        url = self._url(path)
        token = self._ensure_csrf_token(service_path or path)
        logger.debug("DELETE %s", url)
        try:
            response = self._session.delete(
                url,
                headers={"X-CSRF-Token": token},
                timeout=self._timeout,
                verify=self._verify_ssl,
            )
        except requests.exceptions.ConnectionError as exc:
            raise SAPConnectionError(str(exc)) from exc
        except requests.exceptions.Timeout as exc:
            raise SAPConnectionError(f"Timeout on DELETE {url}") from exc
        if response.status_code == 403:
            self._invalidate_csrf_token()
            raise SAPAuthError("CSRF token rejected (403)")
        self._raise_for_status(response)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _url(self, path: str) -> str:
        return urljoin(self.base_url + "/", path.lstrip("/"))

    @staticmethod
    def _raise_for_status(response: requests.Response) -> None:
        if response.status_code == 401:
            raise SAPAuthError("Authentication failed (401)")
        if response.status_code == 403:
            raise SAPAuthError("Forbidden (403)")
        try:
            response.raise_for_status()
        except requests.exceptions.HTTPError as exc:
            raise SAPRequestError(
                f"HTTP {response.status_code}: {response.text[:200]}"
            ) from exc
