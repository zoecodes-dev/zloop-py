"""바깥 스킬·도구 찾기 — 숫자는 API 가 준 것만."""
import argparse
import json
import subprocess
import time
import urllib.parse
import urllib.request


def github(topic, stars, since):
    got = subprocess.run(["gh", "search", "repos", topic, f"--stars=>={stars}", "--sort", "stars", "--limit", "15",
                          "--json", "fullName,stargazersCount,pushedAt,url"], capture_output=True, text=True)
    if got.returncode:
        raise OSError(got.stderr.strip().split("\n")[0])
    return [("GitHub", r["fullName"], r["url"], r["pushedAt"][:10], f"별 {r['stargazersCount']}",
             r["pushedAt"][:10] < since) for r in json.loads(got.stdout)]


def hackernews(topic, days):
    query = urllib.parse.urlencode({"query": topic, "tags": "story", "hitsPerPage": 10,
                                    "numericFilters": f"created_at_i>{int(time.time()) - days * 86400}"})
    with urllib.request.urlopen(f"https://hn.algolia.com/api/v1/search?{query}", timeout=20) as got:
        hits = json.load(got)["hits"]
    return [("HN", h["title"], h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}",
             h["created_at"][:10], f"점수 {h['points']}", False) for h in hits]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("topic", nargs="+")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--stars", type=int, default=200)
    a = ap.parse_args()
    topic = " ".join(a.topic)
    since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - a.days * 86400))
    rows = []
    for name, find in (("gh", lambda: github(topic, a.stars, since)), ("HN", lambda: hackernews(topic, a.days))):
        try:
            rows += find()
        except (OSError, ValueError) as e:
            print(f"- 통로 막힘: {name}: {e}")
    print("| 출처 | 이름 | 날짜 | 별/반응 | 직접 확인 |\n|---|---|---|---|---|")
    for source, title, url, day, score, old in rows:
        print(f"| {source} | [{title}]({url}){' (이전)' if old else ''} | {day} | {score} | 미확인 |")


if __name__ == "__main__":
    main()
