import sys, time, os, base64, sqlite3, statistics, json
from pathlib import Path

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
from server import process
from ingest import read

db = sqlite3.connect(
    Path(os.environ["ECHO_UCI"]).resolve().as_uri() + "?mode=ro", uri=True
)
data = "订单号,付款日期,商品,实付,数量\n" + "".join(
    f"L{i},{t[:10]},{sku},{amt},{qty}\n"
    for i, (t, sku, amt, qty) in enumerate(
        db.execute(
            "select ts,sku,pence,qty from detail where qty>0 and pence>0 and sku<>'' order by rowid limit 100000"
        )
    )
)
f = dict(
    name="a.csv",
    data=base64.b64encode(data.encode()).decode(),
    platform="UCI",
    shop="test",
    kind="订单",
    unit="分",
)
f["map"] = read(f)[0]["map"]
t = time.monotonic()
r = process("import", dict(files=[f]))
load = time.monotonic() - t
elapsed = []
for i in range(6):
    start = time.monotonic()
    d = process(
        "report",
        dict(
            token=r["token"],
            q="各商品实付环比",
            month="2010-01",
            dim=4,
            metric="paid",
            fast=True,
        ),
    )
    elapsed.append(time.monotonic() - start)
    assert d["current"]["paid"] == sum(
        int(line.split(",")[3])
        for line in data.splitlines()[1:]
        if line.split(",")[1].startswith("2010-01")
    )
res = dict(
    load=load,
    cold=elapsed[0],
    repeat=statistics.median(elapsed[1:]),
    rows=r["audit"][0]["ok"],
    value=d["current"]["paid"],
)
print(res, flush=True)
Path(sys.argv[2]).write_text(json.dumps(res, indent=2))
