"""HTTP API client for the CBIT Hotel Operations assessment API."""

import logging
import os
import time
from typing import Any, Dict, List, Optional

import requests
from dotenv import load_dotenv

logger = logging.getLogger("hotel.api")


class ApiError(Exception):
    """Raised when an API request fails after handling or returns invalid data."""

    def __init__(self, message: str, status_code: Optional[int] = None, payload: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


class NoDayRunningError(ApiError):
    """Raised when the API reports that no hotel day is currently active (HTTP 409)."""


class HotelApiClient:
    """Thread-safe/rate-limited client for the Azzurro Hotel v1 API."""

    DEFAULT_BASE_URL = "https://ai-interview.azzurrohotels.com/api/hotel/v1"

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: float = 10.0,
        min_request_interval: Optional[float] = None,
        max_retries: int = 3,
    ) -> None:
        load_dotenv()

        self.api_key = (api_key or os.getenv("HOTEL_API_KEY", "")).strip()
        if not self.api_key or self.api_key == "your_hotel_api_key_here":
            raise ValueError(
                "HOTEL_API_KEY environment variable is missing or placeholder. "
                "Set HOTEL_API_KEY in your environment or .env file."
            )

        raw_url = (base_url or os.getenv("HOTEL_API_BASE_URL") or self.DEFAULT_BASE_URL).strip()
        self.base_url = raw_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries

        if min_request_interval is None:
            min_request_interval = float(os.getenv("HOTEL_MIN_REQUEST_INTERVAL", "0.25"))
        # Stay safely below the 5 requests/sec limit
        self.min_request_interval = max(0.22, min_request_interval)
        self._last_request_ts = 0.0

        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
        )

    def _wait_rate_limit(self) -> None:
        """Sleep if needed to respect the 5 requests/second rate limit."""
        now = time.monotonic()
        elapsed = now - self._last_request_ts
        if elapsed < self.min_request_interval:
            time.sleep(self.min_request_interval - elapsed)
        self._last_request_ts = time.monotonic()

    @staticmethod
    def _summarize_payload(data: Any) -> str:
        """Create a compact, safe log preview without exposing sensitive headers."""
        if data is None:
            return "None"
        text = str(data)
        return text if len(text) <= 220 else text[:217] + "..."

    def _request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Send an HTTP request with rate limiting, sanitized logging, and safe retries."""
        url = f"{self.base_url}/{path.lstrip('/')}"
        is_get = method.upper() == "GET"

        for attempt in range(1, self.max_retries + 1):
            self._wait_rate_limit()
            logger.debug(
                "API Request: %s %s params=%s body=%s (auth=Bearer ***)",
                method,
                path,
                params,
                self._summarize_payload(json_body),
            )

            try:
                response = self.session.request(
                    method=method,
                    url=url,
                    params=params,
                    json=json_body,
                    timeout=self.timeout,
                )
            except requests.exceptions.Timeout as exc:
                logger.warning("API timeout on %s %s (attempt %d/%d)", method, path, attempt, self.max_retries)
                # Only retry GET on read timeout; POST might already have executed server-side
                if is_get and attempt < self.max_retries:
                    time.sleep(0.5 * attempt)
                    continue
                raise ApiError(f"Timeout on {method} {path}: {exc}") from exc
            except requests.exceptions.ConnectionError as exc:
                logger.warning("API connection error on %s %s (attempt %d/%d)", method, path, attempt, self.max_retries)
                if attempt < self.max_retries:
                    time.sleep(0.5 * attempt)
                    continue
                raise ApiError(f"Connection error on {method} {path}: {exc}") from exc
            except requests.exceptions.RequestException as exc:
                raise ApiError(f"Unexpected request error on {method} {path}: {exc}") from exc

            # Parse JSON defensively
            try:
                data = response.json() if response.text else {}
            except ValueError as exc:
                raise ApiError(
                    f"Invalid JSON response from {method} {path} (HTTP {response.status_code})",
                    status_code=response.status_code,
                ) from exc

            if not isinstance(data, dict):
                raise ApiError(
                    f"Expected JSON object from {method} {path}, got {type(data).__name__}",
                    status_code=response.status_code,
                    payload=data,
                )

            logger.debug(
                "API Response: %s %s -> HTTP %d %s",
                method,
                path,
                response.status_code,
                self._summarize_payload(data),
            )

            # Retry safely on rate limits (429) or transient server errors (502/503 for POST, 5xx for GET)
            should_retry_status = response.status_code == 429 or (
                500 <= response.status_code < 600 if is_get else response.status_code in (502, 503)
            )
            if should_retry_status:
                if attempt < self.max_retries:
                    retry_after = float(response.headers.get("Retry-After", 0.75 * attempt))
                    logger.warning(
                        "HTTP %d on %s %s; retrying in %.2fs (attempt %d/%d)",
                        response.status_code,
                        method,
                        path,
                        retry_after,
                        attempt,
                        self.max_retries,
                    )
                    time.sleep(min(retry_after, 5.0))
                    continue

            if response.status_code == 409:
                err_msg = str(data.get("error", "Conflict"))
                if "no hotel day" in err_msg.lower():
                    raise NoDayRunningError(err_msg, status_code=409, payload=data)
                raise ApiError(f"HTTP 409 on {method} {path}: {err_msg}", status_code=409, payload=data)

            if not (200 <= response.status_code < 300):
                err_msg = data.get("error") or data.get("message") or response.text
                raise ApiError(
                    f"HTTP {response.status_code} on {method} {path}: {err_msg}",
                    status_code=response.status_code,
                    payload=data,
                )

            return data

        raise ApiError(f"Exhausted retries for {method} {path}")

    # ------------------------------------------------------------------
    # Documented Endpoints
    # ------------------------------------------------------------------
    def get_status(self) -> Dict[str, Any]:
        """GET /status - Check whether the hotel day has finished."""
        return self._request("GET", "/status")

    def get_rooms(self) -> Dict[str, Any]:
        """GET /rooms - Fetch current state of all 20 rooms."""
        return self._request("GET", "/rooms")

    def get_bookings(self, page: int = 1) -> Dict[str, Any]:
        """GET /bookings - Fetch hourly booking report (paginated)."""
        params = {"page": page} if page > 1 else None
        return self._request("GET", "/bookings", params=params)

    def get_events(self, after: int = 0) -> Dict[str, Any]:
        """GET /events?after=... - Fetch up to 50 newer events."""
        return self._request("GET", "/events", params={"after": after})

    def assign_room(self, booking_id: str, room: int) -> Dict[str, Any]:
        """POST /assign - Assign or move a booking to a room."""
        return self._request("POST", "/assign", json_body={"booking_id": booking_id, "room": int(room)})

    def clean_room(self, room: int) -> Dict[str, Any]:
        """POST /clean - Send a cleaner into a dirty unoccupied room."""
        return self._request("POST", "/clean", json_body={"room": int(room)})

    def repair_room(self, room: int) -> Dict[str, Any]:
        """POST /repair - Send the repair person to fix a room."""
        return self._request("POST", "/repair", json_body={"room": int(room)})

    def reply_message(
        self,
        message_id: str,
        text: str,
        topics: List[str],
        escalate: bool,
    ) -> Dict[str, Any]:
        """POST /reply - Reply once to a guest message with topics and escalate flag."""
        return self._request(
            "POST",
            "/reply",
            json_body={
                "message_id": message_id,
                "text": text,
                "topics": topics,
                "escalate": bool(escalate),
            },
        )
