
import os, sqlite3, tempfile, sys
sys.path.insert(0, ".")
from fundana import db as fdb
p = os.path.join(tempfile.mkdtemp(), "t.db")
c = sqlite3.connect(p)
c.row_factory = sqlite3.Row
r1 = fdb.migrate(c)
cols = [x[1] for x in c.execute("PRAGMA table_info(forward_observation_revision)")]
idx = [x[1] for x in c.execute("PRAGMA index_list(forward_observation_revision)")]
print("migrate1:", r1 if not isinstance(r1, dict) else r1)
print("cols_new:", [x for x in cols if x in ("formula_contract","config_hash","input_hash","prev_input_hash","trigger","supersedes_revision_id")])
print("index:", [x for x in idx if "input_hash" in x])
print("versions:", c.execute("SELECT COUNT(*), MAX(version) FROM schema_migration").fetchone()[:])
r2 = fdb.migrate(c)
print("migrate2:", r2)
c.close()
