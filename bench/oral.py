import json, urllib.request, time
from pathlib import Path

root = Path(__file__).resolve().parent
ref = json.loads((root / "oral_cases.json").read_text())
out = []
for row in ref:
    start = time.monotonic()
    req = urllib.request.Request(
        "http://127.0.0.1:8778/trends",
        json.dumps(dict(text=row["q"])).encode(),
        {"Content-Type": "application/json"},
    )
    r = json.load(urllib.request.urlopen(req, timeout=180))
    m, region, k, tool = row["target"]
    actual = [r.get("a"), r.get("market"), r.get("metric"), r.get("tool")]
    ok = actual == row["target"] and r.get("series") == row["series"]
    out.append(
        dict(
            **row,
            actual=actual,
            ok=ok,
            seconds=round(time.monotonic() - start, 3),
            trace=r.get("trace"),
        )
    )
    (root / "oral_results.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1)
    )
    print(actual, ok, flush=True)
