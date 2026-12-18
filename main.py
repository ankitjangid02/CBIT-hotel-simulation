"""Entry point for the CBIT Hotel Operations API simulation runner."""

import argparse
import logging
import os
import sys
from pathlib import Path

from api_client import ApiError, HotelApiClient, NoDayRunningError
from simulation import HotelOperationsEngine


def setup_logging(level_name: str) -> None:
    """Configure console and file logging without exposing secrets."""
    level = getattr(logging, level_name.upper(), logging.INFO)
    log_dir = Path("logs")
    log_dir.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    root_logger.handlers.clear()

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    file_handler = logging.FileHandler(log_dir / "hotel_run.log", encoding="utf-8")
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)


def main() -> int:
    parser = argparse.ArgumentParser(description="CBIT Hotel Day Simulation Runner")
    parser.add_argument(
        "--status-check",
        action="store_true",
        help="Check GET /status once and exit.",
    )
    parser.add_argument(
        "--log-level",
        default=os.getenv("HOTEL_LOG_LEVEL", "INFO"),
        help="Logging level (DEBUG, INFO, WARNING, ERROR).",
    )
    args = parser.parse_args()

    setup_logging(args.log_level)
    logger = logging.getLogger("hotel.main")

    try:
        client = HotelApiClient()
    except ValueError as exc:
        logger.error("Configuration error: %s", exc)
        return 1

    if args.status_check:
        try:
            status = client.get_status()
            logger.info("API Status: %s", status)
            return 0
        except NoDayRunningError as exc:
            logger.info("API Status (HTTP 409): %s", exc)
            return 0
        except ApiError as exc:
            logger.error("Status check failed: %s", exc)
            return 2

    engine = HotelOperationsEngine(client)
    engine.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
