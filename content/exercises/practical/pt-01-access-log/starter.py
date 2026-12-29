from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class LogEntry:
    ip: str
    ts: datetime  # timezone-aware
    method: str
    path: str  # without the query string
    status: int
    size: int  # bytes; "-" in the log means 0
    duration_s: float


def parse_line(line: str) -> LogEntry | None:
    """Parse one access-log line, or return None if it is malformed."""
    raise NotImplementedError
