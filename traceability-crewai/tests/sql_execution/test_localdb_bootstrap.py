"""Pure process/cursor doubles for the bounded LocalDB bootstrap; no SQL engine."""
from pathlib import Path
from unittest.mock import patch

import pytest

from traceability_localdb_runtime import bootstrap as b
from traceability_sql_agent.contracts import AgentError


PIPE = r"np:\\.\pipe\LOCALDB#AABB1234\tsql\query"
LIFECYCLE = {"name": "CapstoneLocalDB", "owner": r"DELL\WIN", "version": "15.0.4382.1", "state": "Running", "pipe": PIPE}
IDENTITY = {"database_name": "master", "engine_server_name": r"DELL\LOCALDB#AABB1234", "engine_major": 15,
    "is_localdb": 1, "windows_user": r"DELL\WIN", "transaction_count": 0,
    "can_create_database": 1, "existing_database_id": None}


class FakeCursor:
    def __init__(self, connection): self.connection, self.description, self.rows = connection, [], []
    def execute(self, query):
        self.connection.queries.append(query)
        if query == b.MASTER_IDENTITY_SQL: values = [self.connection.identity]
        elif query == b.DATABASE_STATUS_SQL: values = self.connection.files
        elif query == b.CREATE_DATABASE_SQL:
            if self.connection.create_failure: raise RuntimeError("[42000] private failure")
            values = []
        else: raise AssertionError("Unapproved query")
        self.description = [(k,) for k in values[0]] if values else []
        self.rows = [tuple(v[k[0]] for k in self.description) for v in values]
        return self
    def fetchall(self): return self.rows
    def nextset(self): return False
    def close(self): pass


class FakeConnection:
    autocommit = True
    def __init__(self):
        self.identity = dict(IDENTITY)
        self.files = [{"name": "CapstoneTraceability", "state_desc": "ONLINE", "is_read_only": False,
            "type_desc": kind, "physical_name": str(path)} for kind,path in [("ROWS",b.DATA_FILE),("LOG",b.LOG_FILE)]]
        self.queries, self.closed, self.create_failure = [], False, False
    def cursor(self): return FakeCursor(self)
    def close(self): self.closed = True


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(b,"current_windows_user",lambda:r"DELL\WIN")
    tool = tmp_path/"SqlLocalDB.exe"
    tool.write_text("fake")
    monkeypatch.setattr(b,"LOCALDB_EXE",tool)
    directory = tmp_path/"data"
    monkeypatch.setattr(b,"DATA_DIRECTORY",directory)
    monkeypatch.setattr(b,"DATA_FILE",directory/"CapstoneTraceability.mdf")
    monkeypatch.setattr(b,"LOG_FILE",directory/"CapstoneTraceability_log.ldf")
    return b.LocalDBBootstrap("a"*64)


def test_exact_fixed_create_statement_has_literal_windows_paths():
    assert "\r" not in b.CREATE_DATABASE_SQL and "\t" not in b.CREATE_DATABASE_SQL
    assert r"D:\WKU_CIS\Capstone\runtime\localdb\CapstoneTraceability.mdf" in b.CREATE_DATABASE_SQL
    assert not any(s in b.CREATE_DATABASE_SQL.upper() for s in ["DROP ","INSERT ","UPDATE ","DELETE "])


@pytest.mark.parametrize("digest",["", "a"*63, "A"*64, "g"*64])
def test_authorization_digest_required(digest):
    with pytest.raises(AgentError): b.LocalDBBootstrap(digest)


def test_physical_identity_matches_only_observed_pipe():
    assert b.physical_instance_matches(IDENTITY,LIFECYCLE)
    assert not b.physical_instance_matches({**IDENTITY,"engine_server_name":r"DELL\LOCALDB#0000"},LIFECYCLE)
    assert not b.physical_instance_matches(IDENTITY,{**LIFECYCLE,"pipe":r"np:\\remote\pipe\LOCALDB#AABB1234\tsql\query"})
    assert not b.physical_instance_matches(IDENTITY,{**LIFECYCLE,"pipe":r"np:\\X\pipe\LOCALDB#AABB1234\tsql\query"})


def test_parse_info_retains_pipe_colons():
    info = "\n".join(["Name: CapstoneLocalDB",r"Owner: DELL\WIN","Version: 15.0.4382.1","State: Running","Instance pipe name: "+PIPE])
    assert b.LocalDBBootstrap.parse_info(info)==LIFECYCLE


@pytest.mark.parametrize("version_output",["15.0.4382.1","Microsoft SQL Server 2019 (15.0.4382.1)"])
def test_create_start_order_and_observed_identity(env,monkeypatch,version_output):
    calls=[]
    info = "\n".join(["Name: CapstoneLocalDB",r"Owner: DELL\WIN","Version: 15.0.4382.1","State: Running","Instance pipe name: "+PIPE])
    def command(*args):
        calls.append(args)
        return version_output if args==("versions",) else "MSSQLLocalDB" if args==("info",) else info if args==("info","CapstoneLocalDB") else "ok"
    monkeypatch.setattr(env,"_command",command)
    result=env.prepare_instance()
    assert all(result[k]==v for k,v in LIFECYCLE.items())
    assert calls==[("versions",),("info",),("create","CapstoneLocalDB","15.0"),("start","CapstoneLocalDB"),("info","CapstoneLocalDB")]


def test_existing_instance_stops_before_create(env,monkeypatch):
    calls=[]
    def command(*args):
        calls.append(args)
        return "15.0.4382.1" if args==("versions",) else "CapstoneLocalDB"
    monkeypatch.setattr(env,"_command",command)
    with pytest.raises(AgentError,match="already exists"): env.prepare_instance()
    assert len(calls)==2 and not env.instance_created


def test_wrong_windows_user_stops_before_process(env,monkeypatch):
    monkeypatch.setattr(b,"current_windows_user",lambda:r"OTHER\USER")
    monkeypatch.setattr(env,"_command",lambda *a:pytest.fail("unexpected process"))
    with pytest.raises(AgentError): env.prepare_instance()


def test_unapproved_localdb_command_never_launches(env):
    with patch.object(b.subprocess,"run",side_effect=AssertionError("must not run")):
        with pytest.raises(AgentError): env._command("delete","CapstoneLocalDB")


def test_database_creation_follows_identity_and_file_checks(env,monkeypatch):
    connection=FakeConnection()
    monkeypatch.setattr(env,"_open_master",lambda:connection)
    result=env.create_database(LIFECYCLE)
    assert result["status"]=="DATABASE_CREATED_VERIFIED"
    assert connection.queries==[b.MASTER_IDENTITY_SQL,b.CREATE_DATABASE_SQL,b.DATABASE_STATUS_SQL]
    assert connection.closed and env.database_created


@pytest.mark.parametrize("key,value",[("database_name","wrong"),("engine_major",16),("is_localdb",0),
    ("windows_user",r"OTHER\USER"),("transaction_count",1),("can_create_database",0),
    ("existing_database_id",7),("engine_server_name",r"DELL\LOCALDB#0000")])
def test_identity_permissions_or_existing_database_block_create(env,monkeypatch,key,value):
    connection=FakeConnection()
    connection.identity[key]=value
    monkeypatch.setattr(env,"_open_master",lambda:connection)
    with pytest.raises(AgentError): env.create_database(LIFECYCLE)
    assert connection.queries==[b.MASTER_IDENTITY_SQL]
    assert connection.closed and not env.database_creation_attempted


def test_existing_file_is_never_overwritten_or_attached(env,monkeypatch):
    b.DATA_DIRECTORY.mkdir()
    b.DATA_FILE.write_text("preserve me")
    connection=FakeConnection()
    monkeypatch.setattr(env,"_open_master",lambda:connection)
    with pytest.raises(AgentError): env.create_database(LIFECYCLE)
    assert b.DATA_FILE.read_text()=="preserve me" and b.CREATE_DATABASE_SQL not in connection.queries


def test_tls_failure_stops_without_directory_creation(env,monkeypatch):
    def fail(): raise RuntimeError("08001","SSL Provider: certificate chain not trusted; secret")
    monkeypatch.setattr(env,"_open_master",fail)
    with pytest.raises(AgentError) as caught: env.create_database(LIFECYCLE)
    assert caught.value.code=="TLS_CERTIFICATE_OR_ENCRYPTION_FAILURE"
    assert not b.DATA_DIRECTORY.exists() and not env.database_creation_attempted
    assert "secret" not in str(env.events)


def test_create_error_is_unknown_and_never_retried(env,monkeypatch):
    connection=FakeConnection()
    connection.create_failure=True
    monkeypatch.setattr(env,"_open_master",lambda:connection)
    with pytest.raises(AgentError): env.create_database(LIFECYCLE)
    assert connection.queries.count(b.CREATE_DATABASE_SQL)==1
    assert next(e for e in env.events if e["operation"]=="BOOTSTRAP_FAILURE")["database_creation_outcome"]=="UNKNOWN"
    assert connection.closed and not env.database_created


@pytest.mark.parametrize("field,value",[("state_desc","OFFLINE"),("is_read_only",True),("physical_name",r"D:\wrong.mdf")])
def test_postcreate_mismatch_stops_and_preserves_database(env,monkeypatch,field,value):
    connection=FakeConnection()
    connection.files[0][field]=value
    monkeypatch.setattr(env,"_open_master",lambda:connection)
    with pytest.raises(AgentError): env.create_database(LIFECYCLE)
    assert env.database_created and connection.closed
    assert all("DROP " not in query for query in connection.queries)


def test_only_two_master_reads_are_allowed(env):
    connection=FakeConnection()
    with pytest.raises(AgentError): env._rows(connection,"SELECT arbitrary")
    assert not connection.queries


def test_server_permission_probe_uses_documented_server_scope():
    # SQL Server server-level probes use NULL for both securable and class.
    # Preserve this independently reviewed form: the prior live run returned
    # NULL for the invalid SERVER-class probe despite fake positive tests.
    assert "HAS_PERMS_BY_NAME(NULL,NULL,'CREATE ANY DATABASE')" in b.MASTER_IDENTITY_SQL
    assert "'SERVER'" not in b.MASTER_IDENTITY_SQL


@pytest.mark.parametrize("value",[None, True, False, "1", 1.0, 2, -1])
def test_indeterminate_permission_is_distinct_from_denial(env,monkeypatch,value):
    connection=FakeConnection(); connection.identity["can_create_database"]=value
    monkeypatch.setattr(env,"_open_master",lambda:connection)
    with pytest.raises(AgentError) as caught: env.create_database(LIFECYCLE)
    assert caught.value.code=="PERMISSION_CHECK_INDETERMINATE"
    assert not env.database_creation_attempted and connection.closed
    assert connection.queries==[b.MASTER_IDENTITY_SQL]
    assert env.events[-1]["operation"]=="MASTER_CLOSE"


def test_explicit_denial_is_reported_only_for_integer_zero(env,monkeypatch):
    connection=FakeConnection(); connection.identity["can_create_database"]=0
    monkeypatch.setattr(env,"_open_master",lambda:connection)
    with pytest.raises(AgentError) as caught: env.create_database(LIFECYCLE)
    assert caught.value.code=="TARGET_PERMISSIONS_INCOMPLETE"
    assert not env.database_creation_attempted and connection.closed
