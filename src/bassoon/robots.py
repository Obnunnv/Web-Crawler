"""Robots exclusion rules with longest-match precedence."""
from urllib.parse import quote


def matches(pattern: str, path: str) -> bool:
    anchored = pattern.endswith("$")
    if anchored:
        pattern = pattern[:-1]
    parts = pattern.split("*")
    if not path.startswith(parts[0]):
        return False
    pos = len(parts[0])
    if anchored and len(parts) > 1:
        if not path.endswith(parts[-1]):
            return False
        end = len(path) - len(parts[-1])
        if end < pos:
            return False
        middle = parts[1:-1]
    else:
        end = len(path)
        middle = parts[1:]
    for part in middle:
        index = path.find(part, pos, end)
        if index < 0:
            return False
        pos = index + len(part)
    return not anchored or len(parts) > 1 or pos == len(path)


class Robots:
    def __init__(self, text: str):
        self.groups: list[tuple[list[str], list[tuple[bool, str]]]] = []
        self.sitemaps: list[str] = []
        agents: list[str] = []
        rules: list[tuple[bool, str]] = []
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            key, sep, value = line.partition(":")
            if not sep:
                continue
            key, value = key.strip().lower(), value.strip()
            if key == "sitemap":
                self.sitemaps.append(value)
            elif key == "user-agent":
                if rules:
                    self.groups.append((agents, rules))
                    agents, rules = [], []
                agents.append(value.lower())
            elif key in {"allow", "disallow"} and agents and value:
                rules.append((key == "allow", quote(value, safe="/%*?$=:@!&'()+,;~-._")))
        if agents:
            self.groups.append((agents, rules))

    def allowed(self, path: str, agent: str) -> bool:
        agent = agent.lower()
        path = quote(path, safe="/%?=:@!&'()+,;~-._")
        best = -1
        selected: list[tuple[bool, str]] = []
        for agents, rules in self.groups:
            for name in agents:
                score = 0 if name == "*" else (len(name) if name and name in agent else -1)
                if score > best:
                    best, selected = score, list(rules)
                elif score == best and score >= 0:
                    selected.extend(rules)
        matches_found = [(len(rule.replace("*", "").rstrip("$")), allow)
                         for allow, rule in selected if matches(rule, path)]
        return max(matches_found)[1] if matches_found else True


