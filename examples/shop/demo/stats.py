"""Counts the lines of visits.py on its input. Run it with ``deploy/stats.sh``."""

import json
import sys
from collections import Counter, defaultdict


def read(lines):
    for line in lines:
        try:
            visit = json.loads(line)
        except ValueError:
            continue  # Something else in the log.
        if isinstance(visit, dict) and "visit" in visit:
            yield visit


def report(lines):
    visitors, logins, pages = defaultdict(set), defaultdict(set), Counter()
    sources, paths, bots = defaultdict(set), Counter(), 0
    for visit in read(lines):
        day, who = visit["day"], visit["visitor"]
        if visit.get("bot"):
            bots += 1
            continue
        visitors[day].add(who)
        if visit["visit"] == "login":
            logins[day].add(who)
            continue
        pages[day] += 1
        paths[visit["path"]] += 1
        if "from" in visit:
            sources[visit["from"]].add((day, who))
    if not visitors:
        return "No visits yet."
    rows = [f"{'Day':<12}{'Visitors':>9}{'Logged in':>11}{'Pages':>7}"]
    rows += [
        f"{day:<12}{len(visitors[day]):>9}{len(logins[day]):>11}{pages[day]:>7}"
        for day in sorted(visitors)
    ]
    counts = Counter({name: len(people) for name, people in sources.items()})
    for title, found in [("Came from (visitors)", counts), ("Pages opened", paths)]:
        if found:
            rows += ["", title]
            rows += [f"{count:>6}  {name}" for name, count in found.most_common(10)]
    rows += ["", f"Not counted: {bots} by programs, such as search engines."]
    return "\n".join(rows)


if __name__ == "__main__":
    print(report(sys.stdin))
