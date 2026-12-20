import asyncio
import base64
import os
import secrets
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from starlette.concurrency import run_in_threadpool

from ingest import LABELS, REQUIRED, TYPES, ingest, read
from ledger import Ledger
from planner import run

root = Path(__file__).resolve().parent

cache = {}
lock = threading.Lock()


def sweep():
    for key in list(cache):
        if cache[key][0] < time.monotonic() - 7200:
            del cache[key]


@asynccontextmanager
async def lifespan(app):
    async def clean():
        while True:
            await asyncio.sleep(60)
            with lock:
                sweep()

    app.state.clean = asyncio.create_task(clean())
    try:
        yield
    finally:
        app.state.clean.cancel()


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


@app.get("/favicon.ico")
def icon():
    return FileResponse(root / "static/icon.svg", media_type="image/svg+xml")


@app.middleware("http")
async def local(req: Request, call_next):
    host = req.headers.get("host")
    if (
        host not in ("127.0.0.1:8778", "localhost:8778")
        or req.headers.get("origin", "http://" + host) != "http://" + host
        or req.headers.get("sec-fetch-site", "none") not in ("same-origin", "none")
    ):
        return JSONResponse({}, 403)
    if req.method == "POST":
        length = req.headers.get("content-length", "")
        if (
            not length.isdigit()
            or int(length) > 60 * 1024**2
            or req.headers.get("content-type") != "application/json"
        ):
            return JSONResponse({"error": "请求过大，请分批或压缩列数"}, 413)
    resp = await call_next(req)
    resp.headers.update(
        {
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
            "X-Content-Type-Options": "nosniff",
        }
    )
    return resp


@app.get("/")
def home():
    return FileResponse(root / "static/index.html")


def demo():
    fs = []
    for path in sorted((root / "samples").glob("*.csv")):
        f = dict(
            name=path.name,
            data=base64.b64encode(path.read_bytes()).decode(),
            kind=path.stem[2:],
            platform=path.stem[:2],
            shop="示范店",
            unit="元",
        )
        f["map"] = read(f)[0]["map"]
        fs.append(f)
    return fs


def process(action, p):
    if action == "preview":
        meta = read(p)[0]
        return dict(**meta, labels=LABELS, types=TYPES, required=REQUIRED)
    key = p.get("token", "")
    if action in ("demo", "import"):
        rows, audit, notes = ingest(demo() if action == "demo" else p["files"])
        db = Ledger(rows)
        result = run(db, {})
        token = secrets.token_urlsafe(24)
        with lock:
            sweep()
            if (
                len(cache) >= 12
                or sum(len(v[1].rows) for k, v in cache.items() if k != key) + len(rows)
                > 500000
            ):
                raise ValueError("本地内存已满，请清空其他标签页账本或重启")
            cache.pop(key, None)
            cache[token] = (time.monotonic(), db)
        return dict(
            **result,
            audit=audit,
            notes=notes,
            token=token,
            shops=sorted(set((r["platform"], r["shop"]) for r in rows)),
            history=bool(os.getenv("ECHO_UCI")),
            model=bool(os.getenv("ECHO_MODEL")),
        )
    with lock:
        sweep()
        if action == "delete":
            cache.pop(key, None)
            return {}
        if key not in cache:
            raise ValueError("账本已释放，请重新导入")
        rows = cache[key][1]
    if action == "report":
        return run(rows, p)
    raise ValueError("未知操作")


@app.post("/api/{action}")
async def api(action: str, req: Request):
    try:
        return await run_in_threadpool(process, action, await req.json())
    except ValueError as e:
        return JSONResponse({"error": str(e)[:180]}, 400)
    except Exception:
        return JSONResponse({"error": "文件或参数无法解析，请检查表头及格式"}, 400)


@app.get("/app.js")
def script():
    return FileResponse(root / "static/app.js", media_type="text/javascript")


@app.get("/style.css")
def style():
    return FileResponse(root / "static/style.css", media_type="text/css")


if os.getenv("ECHO_UCI"):
    import trends6

    trends6.bind(app)

    @app.get("/history.js")
    def history_js():
        return FileResponse(root / "static/history.js", media_type="text/javascript")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8778, access_log=False)
