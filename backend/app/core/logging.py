"""Central logging configuration."""

import logging


def configure_logging(level: str = "INFO") -> None:
    """Configure concise console logging without duplicating existing handlers."""
    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    if not root_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter(
                fmt="%(asctime)s %(levelname)s %(name)s - %(message)s",
                datefmt="%Y-%m-%dT%H:%M:%S",
            )
        )
        root_logger.addHandler(handler)

    logging.getLogger("sqlalchemy.engine").setLevel("WARNING")
