import reference as ref, sys, sqlite3, os, json
from pathlib import Path

src = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(src))
import trends6 as t

ref.E = Path(sys.argv[2])
ref.db = sqlite3.connect(t.URI, uri=True)
ref.send = lambda _, q: t.ask(t.Ask(text=q, mode=os.getenv("MODE", "agent")))
ref.run(sys.argv[3])
