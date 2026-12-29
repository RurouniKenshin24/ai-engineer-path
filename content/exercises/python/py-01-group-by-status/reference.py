from collections import defaultdict


def group_by_status(lines: list[str]) -> dict[int, list[str]]:
    """Return the paths for each status code, in input order, skipping malformed lines."""
    paths_by_status: defaultdict[int, list[str]] = defaultdict(list)
    for line in lines:
        fields = line.split()
        if len(fields) != 3:
            continue
        _method, path, status = fields
        try:
            code = int(status)
        except ValueError:
            continue
        paths_by_status[code].append(path)
    return dict(paths_by_status)
