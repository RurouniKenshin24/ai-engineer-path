import re
from dataclasses import dataclass
from datetime import datetime

_LINE = re.compile(
    r"(?P<ip>\S+) \S+ \S+ \[(?P<ts>\d{2}/[A-Z][a-z]{2}/\d{4}:\d{2}:\d{2}:\d{2} [+-]\d{4})\] "
    r'"(?P<method>[A-Z]+) (?P<target>\S+) (?P<protocol>\S+)" '
    r"(?P<status>\d{3}) (?P<size>\d+|-) (?P<duration>\d+(?:\.\d+)?)"
)
_TIME_FORMAT = "%d/%b/%Y:%H:%M:%S %z"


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
    match = _LINE.fullmatch(line.strip())
    if match is None:
        return None
    try:
        ts = datetime.strptime(match["ts"], _TIME_FORMAT)
    except ValueError:  # a date that does not exist, or an unknown month
        return None
    return LogEntry(
        ip=match["ip"],
        ts=ts,
        method=match["method"],
        path=match["target"].partition("?")[0],
        status=int(match["status"]),
        size=0 if match["size"] == "-" else int(match["size"]),
        duration_s=float(match["duration"]),
    )
