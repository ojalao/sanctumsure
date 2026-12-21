"""Every request commits before its response is sent. FastAPI's default for yield dependencies
finishes them after the response, so a client could be told a change succeeded before it was
saved (or when the commit then failed). Guard against a route quietly reverting to that default."""
import pathlib
import re

APP = pathlib.Path(__file__).resolve().parents[1] / "app"


def test_every_get_db_dependency_commits_before_responding():
    offenders = []
    for path in APP.rglob("*.py"):
        for n, line in enumerate(path.read_text().splitlines(), 1):
            for m in re.finditer(r"Depends\(get_db\b([^)]*)\)", line):
                if 'scope="function"' not in m.group(1):
                    offenders.append(f"{path.relative_to(APP)}:{n}")
    assert not offenders, "Use Depends(get_db, scope=\"function\"): " + ", ".join(offenders)
