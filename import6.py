"""Chen, D. Online Retail II, UCI 502, CC BY 4.0. Source timestamps preserved."""

from pathlib import Path
import sqlite3, hashlib, json, os
from decimal import Decimal, ROUND_HALF_UP
from python_calamine import CalamineWorkbook

D = Path(__file__).resolve().parent / "data/uci"
src = D / "online_retail_II.xlsx"
book = CalamineWorkbook.from_path(str(src))
tmp = D / "build.tmp"
tmp.unlink(missing_ok=True)
c = sqlite3.connect(tmp)
c.executescript("""pragma journal_mode=off;pragma synchronous=off;pragma temp_store=file;
create table detail(inv text,ts text,sku text,qty integer,pence integer,market text,customer text,cancel integer);
""")


def code(x):
    return str(int(x)) if isinstance(x, float) and x.is_integer() else str(x)


first = set()
audit = []
for i, sheet in enumerate(book.sheet_names):
    sh = book.get_sheet_by_index(i)
    it = sh.iter_rows()
    print(sheet, next(it), flush=True)
    buf = []
    n = over = bad = 0
    for inv, sku, desc, qty, ts, price, cust, country in it:
        n += 1
        if n == 1:
            print(inv, ts, price, flush=True)
        inv = code(inv)
        if i == 0:
            first.add(inv)
        elif inv in first:
            over += 1
            continue
        if not hasattr(ts, "strftime") or price <= 0 or not qty:
            bad += 1
            continue
        p = int(
            (Decimal(str(price)) * int(qty) * 100).quantize(
                Decimal(1), rounding=ROUND_HALF_UP
            )
        )
        cancel = int(inv.startswith("C") or qty < 0)
        buf.append(
            (
                inv,
                ts.strftime("%Y-%m-%d %H:%M:%S"),
                code(sku),
                int(qty),
                abs(p),
                country,
                code(cust) or None,
                cancel,
            )
        )
        if len(buf) == 10000:
            c.executemany("insert into detail values(?,?,?,?,?,?,?,?)", buf)
            buf = []
    c.executemany("insert into detail values(?,?,?,?,?,?,?,?)", buf)
    audit.append(dict(sheet=sheet, raw=n, overlap=over, invalid=bad))
    print(audit[-1], flush=True)
    del sh, it
c.executescript("""
create index idx_time on detail(ts);
create index idx_market on detail(market,ts);
create index idx_invoice on detail(inv);
create table monthly as select substr(ts,1,7) m,market,sum(case when cancel=0 then pence else 0 end) gross,sum(case when cancel=1 then pence else 0 end) credits,count(distinct case when cancel=0 then inv end) invoices,sum(case when cancel=0 then qty else 0 end) units,count(distinct case when cancel=0 then customer end) buyers from detail group by 1,2;
create unique index month_market on monthly(m,market);
""")
info = dict(
    sheets=audit,
    sha256=hashlib.sha256(src.read_bytes()).hexdigest(),
    counts=c.execute(
        "select count(*),count(distinct inv),min(ts),max(ts),count(distinct market) from detail"
    ).fetchone(),
)
print(info)
print(c.execute("select distinct market from detail").fetchall())
c.close()
os.replace(tmp, D / "uk.db")
(D / "audit.json").write_text(json.dumps(info, indent=2))
