from model_monitor.cli import main
from model_monitor.domain.enums import ModelState
from model_monitor.storage.sqlite_store import SQLiteStore
def test_sync_without_online_does_not_create_db(tmp_path):
 p=tmp_path/"missing.db";assert main(["--db",str(p),"sync"])==3;assert not p.exists()
def test_probe_without_online_does_not_create_db(tmp_path):
 p=tmp_path/"missing.db";assert main(["--db",str(p),"probe"])==3;assert not p.exists()
def test_query_without_registry_returns_four(tmp_path):
 p=tmp_path/"missing.db";assert main(["--db",str(p),"query"])==4;assert not p.exists()
def test_inspect_missing_model_returns_two(tmp_path):
 p=tmp_path/"ready.db";s=SQLiteStore(p);s.init_schema();s.upsert_model("known/model","chat","openai-chat-completions",ModelState.NOT_TESTED)
 assert main(["--db",str(p),"inspect","unknown/model"])==2


def test_empty_sqlite_file_returns_four(tmp_path):
    db = tmp_path / "empty.sqlite"
    db.touch()
    assert main(["--db", str(db), "query"]) == 4
