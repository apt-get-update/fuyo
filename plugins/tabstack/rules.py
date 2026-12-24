# Tab stacks' tag rules: pure string logic, no Qt — test_rules.py runs them on the PC.
# A category (tag) is {id, name, color, patterns}. A pattern matches a URL exactly, or by
# prefix when it ends in '*'. Most specific pattern: longest fixed part, an exact match
# beats a prefix of the same length.
from collections import Counter
from urllib.parse import urlsplit


def matches(pattern, url):
    return url.startswith(pattern[:-1]) if pattern.endswith('*') else url == pattern


def specificity(pattern):
    fixed = pattern[:-1] if pattern.endswith('*') else pattern
    return (len(fixed), 0 if pattern.endswith('*') else 1)


def tab_cats(url, cats):
    """Every category with a pattern matching this URL, in category order."""
    return [c for c in cats if any(matches(p, url) for p in c['patterns'])]


def best_cat(url, cats, counts):
    """The category this tab stacks under: a group (2+ open tabs) beats a lone tag; among
    those the most specific pattern wins; tie: more open tabs, then category order."""
    ms = tab_cats(url, cats)
    if not ms:
        return None
    pool = [c for c in ms if counts.get(c['id'], 0) >= 2] or ms

    def rank(c):
        spec = max(specificity(p) for p in c['patterns'] if matches(p, url))
        return (spec, counts.get(c['id'], 0), -cats.index(c))
    return max(pool, key=rank)


def scopes(url):
    """(label, pattern) ways to tag this URL: the page itself, each path level, the whole
    site. Most specific first; no host: the page only."""
    out = [('This page', url)]
    u = urlsplit(url)
    if u.scheme and u.netloc:
        base = u.scheme + '://' + u.netloc
        segs = [s for s in u.path.split('/') if s]
        for i in range(len(segs), 0, -1):
            path = '/'.join(segs[:i])
            star = '*' if i == len(segs) else '/*'  # the deepest level covers the page itself
            out.append((path + star, base + '/' + path + star))
        out.append(('Whole site', base + '/*'))
    seen, res = set(), []
    for lab, p in out:
        if p not in seen:
            seen.add(p)
            res.append((lab, p))
    return res


def stack_scopes(urls):
    """(label, pattern, covered) scopes for a whole stack: how many of its tabs each scope
    catches, most covering first, then most specific. Only scopes catching 2+ tabs, unless
    the stack is a lone tab (then all its scopes)."""
    cnt, labs = Counter(), {}
    for u in urls:
        for lab, p in scopes(u):
            cnt[p] += 1
            labs[p] = lab
    out = [(labs[p], p, n) for p, n in cnt.items() if n >= 2 or len(urls) == 1]
    out.sort(key=lambda x: (-x[2],) + tuple(-v for v in specificity(x[1])))
    return out


def stack_patterns(urls):
    """The tag patterns for a whole stack: the common scope when it covers every tab,
    else each tab's own page (a mixed stack stays exactly itself)."""
    urls = list(dict.fromkeys(u for u in urls if u))
    if not urls:
        return []
    s = stack_scopes(urls)
    if s and s[0][2] == len(urls):
        return [s[0][1]]
    return urls
