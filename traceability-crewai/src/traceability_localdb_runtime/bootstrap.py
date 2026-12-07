"""Bounded LocalDB preparation for the separately authorized live stage.

Only the fixed instance and database can be created. Existing targets, files,
native errors and uncertain outcomes stop the run; no cleanup or retry occurs.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from traceability_sql_agent.baseline import AcceptedBaseline
from traceability_sql_agent.contracts import AgentError, TargetProfile


LOCALDB_EXE = Path(r"C:\Program Files\Microsoft SQL Server\150\Tools\Binn\SqlLocalDB.exe")
INSTANCE = "CapstoneLocalDB"
DATA_DIRECTORY = Path("D:/WKU_CIS/Capstone/runtime/localdb")
DATA_FILE = DATA_DIRECTORY / "CapstoneTraceability.mdf"
LOG_FILE = DATA_DIRECTORY / "CapstoneTraceability_log.ldf"

MASTER_IDENTITY_SQL = """/* SQL_AGENT:BOOTSTRAP_IDENTITY */
SELECT DB_NAME() AS database_name,
 CONVERT(nvarchar(128),SERVERPROPERTY('ServerName')) AS engine_server_name,
 CONVERT(int,SERVERPROPERTY('ProductMajorVersion')) AS engine_major,
 CONVERT(int,SERVERPROPERTY('IsLocalDB')) AS is_localdb,
 ORIGINAL_LOGIN() AS windows_user, @@TRANCOUNT AS transaction_count,
 HAS_PERMS_BY_NAME(NULL,NULL,'CREATE ANY DATABASE') AS can_create_database,
 DB_ID(N'CapstoneTraceability') AS existing_database_id;"""
DATABASE_STATUS_SQL = """/* SQL_AGENT:BOOTSTRAP_DATABASE */
SELECT d.name,d.state_desc,d.is_read_only, mf.type_desc,mf.physical_name
FROM sys.databases AS d JOIN sys.master_files AS mf ON mf.database_id=d.database_id
WHERE d.name=N'CapstoneTraceability' ORDER BY mf.file_id;"""
CREATE_DATABASE_SQL = r"""CREATE DATABASE [CapstoneTraceability]
ON PRIMARY (NAME=N'CapstoneTraceability',
 FILENAME=N'D:\WKU_CIS\Capstone\runtime\localdb\CapstoneTraceability.mdf',
 SIZE=16MB, FILEGROWTH=64MB)
LOG ON (NAME=N'CapstoneTraceability_log',
 FILENAME=N'D:\WKU_CIS\Capstone\runtime\localdb\CapstoneTraceability_log.ldf',
 SIZE=8MB, FILEGROWTH=64MB);"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def current_windows_user() -> str:
    """Read the Windows security identity, rather than trusting environment text."""
    from ctypes import wintypes
    size = wintypes.ULONG(32768)
    value = ctypes.create_unicode_buffer(size.value)
    api = ctypes.WinDLL("secur32", use_last_error=True).GetUserNameExW
    api.argtypes = [ctypes.c_int, wintypes.LPWSTR, ctypes.POINTER(wintypes.ULONG)]
    api.restype = wintypes.BOOLEAN
    if not api(2, value, ctypes.byref(size)):
        raise AgentError("WINDOWS_IDENTITY_UNAVAILABLE", "Cannot read the current Windows security identity.")
    return value.value


def classify_native_error(exc: Exception) -> dict[str, str]:
    """Publish only a safe classification and SQLSTATE; never a connection string."""
    args = getattr(exc, "args", ())
    state = str(args[0]) if args and re.fullmatch(r"[A-Z0-9]{5}", str(args[0])) else "UNKNOWN"
    text = " ".join(str(v) for v in args).lower()
    if any(v in text for v in ("certificate", "ssl provider", "tls", "证书")):
        code = "TLS_CERTIFICATE_OR_ENCRYPTION_FAILURE"
    elif state in {"HYT00", "HYT01"}:
        code = "CONNECTION_TIMEOUT"
    elif state == "28000":
        code = "AUTHENTICATION_FAILURE"
    else:
        code = "NATIVE_CONNECTION_OR_COMMAND_FAILURE"
    return {"code": code, "sqlstate": state}


def physical_instance_matches(identity: dict, evidence: dict) -> bool:
    pipe = evidence.get("pipe", "")
    match = re.fullmatch(r"np:\\\\\.\\pipe\\(LOCALDB#[A-Za-z0-9]+)\\tsql\\query", pipe, re.I)
    engine = identity.get("engine_server_name")
    return bool(match and isinstance(engine, str) and engine.rsplit("\\", 1)[-1].casefold() == match.group(1).casefold())


class LocalDBBootstrap:
    def __init__(self, authorization_sha256: str):
        if not re.fullmatch(r"[a-f0-9]{64}", authorization_sha256):
            raise AgentError("STAGE_NOT_AUTHORIZED", "A formal live-stage authorization digest is required.")
        self.authorization_sha256 = authorization_sha256
        self.events: list[dict[str, Any]] = []
        self.connection_attempted = False
        self.database_creation_attempted = False
        self.database_created = False
        self.instance_created = False
        self.instance_started = False
        self.master_connected = False
        self.master_identity_verified = False

    def _command(self, *arguments: str) -> str:
        permitted = {("versions",), ("info",), ("info", INSTANCE),
                     ("create", INSTANCE, "15.0"), ("start", INSTANCE)}
        if tuple(arguments) not in permitted:
            raise AgentError("INVALID_REQUEST", "LocalDB command is outside the approved fixed scope.")
        self.events.append({"operation": "LOCALDB_UTILITY", "arguments": list(arguments), "at_utc": now(), "state": "STARTED"})
        event = self.events[-1]
        try:
            result = subprocess.run([str(LOCALDB_EXE), *arguments], capture_output=True,
                encoding="utf-8", errors="replace", timeout=45, check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            event["state"] = "UNKNOWN"
            raise AgentError("LOCALDB_COMMAND_FAILED", "LocalDB utility did not complete; automatic retry is prohibited.") from None
        event.update(exit_code=result.returncode, stdout=result.stdout, stderr=result.stderr)
        event["state"] = "COMPLETED" if result.returncode == 0 else "FAILED"
        if result.returncode:
            raise AgentError("LOCALDB_COMMAND_FAILED", "LocalDB utility reported failure; later steps were stopped.")
        return result.stdout

    @staticmethod
    def parse_info(text: str) -> dict:
        values = {}
        for line in text.splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                values[key.strip().lower()] = value.strip()
        return {"name": values.get("name"), "owner": values.get("owner"),
            "version": values.get("version"), "state": values.get("state"),
            "pipe": values.get("instance pipe name")}

    def prepare_instance(self) -> dict:
        profile = TargetProfile()
        if current_windows_user() != profile.windows_user:
            raise AgentError("TARGET_IDENTITY_MISMATCH", "Current Windows user differs from the approved owner.")
        if not LOCALDB_EXE.is_file():
            raise AgentError("LOCALDB_NOT_INSTALLED", "The approved LocalDB 2019 utility is unavailable.")
        versions = self._command("versions")
        if not any(re.fullmatch(r"(?:15\.\d+(?:\.\d+){0,2}|Microsoft SQL Server 2019 \(15\.\d+\.\d+\.\d+\))", v.strip()) for v in versions.splitlines()):
            raise AgentError("ENGINE_VERSION_MISMATCH", "LocalDB 2019 is not listed by the approved utility.")
        instances = [v.strip() for v in self._command("info").splitlines() if v.strip()]
        if INSTANCE.casefold() in {v.casefold() for v in instances}:
            raise AgentError("INSTANCE_ALREADY_EXISTS", "The named instance already exists; review is required before reuse.")
        self._command("create", INSTANCE, "15.0")
        self.instance_created = True
        self._command("start", INSTANCE)
        self.instance_started = True
        evidence = self.parse_info(self._command("info", INSTANCE))
        valid = (evidence["name"] == INSTANCE and evidence["owner"] == profile.windows_user
            and isinstance(evidence["version"], str) and evidence["version"].startswith("15.")
            and evidence["state"] == "Running" and isinstance(evidence["pipe"], str)
            and re.fullmatch(r"np:\\\\\.\\pipe\\LOCALDB#[A-Za-z0-9]+\\tsql\\query", evidence["pipe"], re.I))
        if not valid:
            raise AgentError("INSTANCE_IDENTITY_MISMATCH", "Observed LocalDB instance identity or state is not the approved target.")
        evidence.update(observed_at_utc=now(), authorization_sha256=self.authorization_sha256)
        return evidence

    def _open_master(self):
        import pyodbc
        self.connection_attempted = True
        return pyodbc.connect(
            "DRIVER={ODBC Driver 18 for SQL Server};SERVER={(localdb)\\CapstoneLocalDB};"
            "DATABASE={master};Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=no;",
            autocommit=True, timeout=10)

    def _rows(self, connection, query: str) -> list[dict]:
        if query not in {MASTER_IDENTITY_SQL, DATABASE_STATUS_SQL}:
            raise AgentError("INVALID_REQUEST", "Unapproved bootstrap query.")
        cursor = connection.cursor()
        try:
            self.events.append({"operation": "MASTER_READ", "query_sha256": hashlib.sha256(query.encode()).hexdigest(), "at_utc": now()})
            cursor.execute(query)
            names = [v[0] for v in cursor.description]
            return [dict(zip(names, row)) for row in cursor.fetchall()]
        finally:
            cursor.close()

    def create_database(self, lifecycle_evidence: dict) -> dict:
        if current_windows_user() != TargetProfile().windows_user:
            raise AgentError("TARGET_IDENTITY_MISMATCH", "Windows identity changed before database preparation.")
        connection = None
        try:
            self.events.append({"operation": "MASTER_CONNECT", "server": TargetProfile().server,
                "database": "master", "encrypt": True, "trust_server_certificate": False, "at_utc": now()})
            connection = self._open_master()
            self.master_connected = True
            if connection.autocommit is not True:
                raise AgentError("INVALID_TRANSACTION_MODE", "Database preparation requires autocommit mode.")
            rows = self._rows(connection, MASTER_IDENTITY_SQL)
            if len(rows) != 1:
                raise AgentError("TARGET_IDENTITY_MISMATCH", "Master connection identity is unavailable.")
            identity = rows[0]
            expected = {"database_name": "master", "engine_major": 15, "is_localdb": 1,
                "windows_user": TargetProfile().windows_user, "transaction_count": 0}
            if any(identity.get(k) != v for k,v in expected.items()) or not physical_instance_matches(identity, lifecycle_evidence):
                raise AgentError("TARGET_IDENTITY_MISMATCH", "Observed master connection does not match the approved LocalDB instance.")
            self.master_identity_verified = True
            self.events.append({"operation": "MASTER_IDENTITY_VERIFIED", "identity": identity, "at_utc": now()})
            permission = identity.get("can_create_database")
            if type(permission) is not int or permission not in (0, 1):
                raise AgentError("PERMISSION_CHECK_INDETERMINATE", "The permission probe returned NULL or an invalid value; effective permission is not established.")
            if permission == 0:
                raise AgentError("TARGET_PERMISSIONS_INCOMPLETE", "The current user cannot create the approved database.")
            if identity.get("existing_database_id") is not None:
                raise AgentError("DATABASE_ALREADY_EXISTS", "The target database already exists; automatic reuse is prohibited.")
            if DATA_FILE.exists() or LOG_FILE.exists():
                raise AgentError("DATABASE_FILE_ALREADY_EXISTS", "A target data/log file already exists; it will not be overwritten or attached.")
            DATA_DIRECTORY.mkdir(parents=True, exist_ok=True)
            cursor = connection.cursor()
            try:
                self.database_creation_attempted = True
                self.events.append({"operation": "CREATE_DATABASE", "script_sha256": hashlib.sha256(CREATE_DATABASE_SQL.encode()).hexdigest(), "at_utc": now(), "state": "STARTED"})
                cursor.execute(CREATE_DATABASE_SQL)
                while cursor.nextset():
                    pass
                self.database_created = True
                self.events[-1]["state"] = "COMPLETED"
            finally:
                cursor.close()
            status = self._rows(connection, DATABASE_STATUS_SQL)
            expected_files = {"ROWS": str(DATA_FILE).casefold(), "LOG": str(LOG_FILE).casefold()}
            if len(status) != 2 or {r["type_desc"] for r in status} != set(expected_files):
                raise AgentError("DATABASE_VERIFICATION_FAILED", "The created database file set differs from the approved plan.")
            for row in status:
                if (row["name"] != TargetProfile().database or row["state_desc"] != "ONLINE"
                    or bool(row["is_read_only"]) or str(Path(row["physical_name"])).casefold() != expected_files[row["type_desc"]]):
                    raise AgentError("DATABASE_VERIFICATION_FAILED", "Database state or file path differs from the approved plan.")
            return {"status": "DATABASE_CREATED_VERIFIED", "master_identity": identity,
                "instance_correlation": "PHYSICAL_NAME_MATCHES_OBSERVED_PIPE", "database_files": status,
                "create_database_sha256": hashlib.sha256(CREATE_DATABASE_SQL.encode()).hexdigest()}
        except AgentError:
            raise
        except Exception as exc:
            safe = classify_native_error(exc)
            self.events.append({"operation": "BOOTSTRAP_FAILURE", **safe, "at_utc": now(),
                "database_creation_outcome": "UNKNOWN" if self.database_creation_attempted else "NOT_ATTEMPTED"})
            raise AgentError(safe["code"], "Native database preparation failed; later steps and automatic retries were stopped.") from None
        finally:
            if connection is not None:
                try:
                    connection.close()
                    self.events.append({"operation": "MASTER_CLOSE", "state": "COMPLETED", "at_utc": now()})
                except Exception:
                    raise AgentError("CLOSE_FAILED", "Master connection did not close cleanly; later steps were stopped.") from None


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def provision(project: Path, output: Path, authorization_path: Path) -> int:
    """One authorized attempt; persisted run claim prevents accidental replay."""
    from traceability_sql_agent.handoff import prepare_request
    from traceability_sql_agent.live_agent import LiveAuthorization, LiveSQLServerAgent
    from traceability_sql_agent.live_backend import LivePyodbcBackend
    from traceability_sql_agent.store import ReceiptStore

    project, output, authorization_path = project.resolve(), output.resolve(), authorization_path.resolve()
    allowed = (project / "artifacts/database").resolve()
    if not output.is_relative_to(allowed) or output == allowed or authorization_path != output / "inputs/authorization.json":
        raise AgentError("INVALID_REQUEST", "Live output and authorization must belong to a dedicated database-stage directory.")
    authorization_bytes = authorization_path.read_bytes()
    authorization = json.loads(authorization_bytes)
    target = authorization.get("target", {})
    if authorization.get("stage") != "LOCALDB_LIVE_EMPTY_SCHEMA" or target != {
        "instance": INSTANCE, "server": TargetProfile().server, "database": TargetProfile().database,
        "windows_user": TargetProfile().windows_user, "engine_major": 15,
        "data_directory": "D:/WKU_CIS/Capstone/runtime/localdb/"}:
        raise AgentError("STAGE_NOT_AUTHORIZED", "Formal authorization does not describe the fixed live scope.")
    digest = hashlib.sha256(authorization_bytes).hexdigest()
    readiness = json.loads((output / "validation/readiness/test_results.json").read_bytes())
    required_sources = {"src/traceability_localdb_runtime/bootstrap.py", "src/traceability_sql_agent/live_agent.py",
        "src/traceability_sql_agent/live_backend.py", "tools/provision_localdb_live.py"}
    hashes = readiness.get("source_hashes_after", {})
    normalized = {key.replace("\\", "/"): value for key,value in hashes.items()}
    if (readiness.get("status") != "PASS" or readiness.get("source_unchanged") is not True
        or not readiness.get("guards", {}).get("installed")
        or any(readiness.get("guards", {}).get("blocked_attempts", {"missing": 1}).values())
        or not required_sources.issubset(normalized)):
        raise AgentError("LIVE_READINESS_FAILED", "The guarded offline readiness check is missing or failed.")
    for relative, expected in normalized.items():
        candidate = (project / relative).resolve()
        if not candidate.is_relative_to(project) or hashlib.sha256(candidate.read_bytes()).hexdigest() != expected:
            raise AgentError("LIVE_READINESS_FAILED", "Source bytes changed after guarded offline readiness verification.")
    claim = output / "live_run_claim.json"
    with claim.open("x", encoding="utf-8") as f:
        json.dump({"state": "IN_PROGRESS", "authorization_sha256": digest, "started_at_utc": now()}, f, indent=2)
        f.flush()
        import os
        os.fsync(f.fileno())
    bootstrap = LocalDBBootstrap(digest)
    result = {"status": "LIVE_FAIL", "simulation": False, "authorization_sha256": digest,
        "started_at_utc": now(), "completed_steps": [], "errors": [],
        "ddl_execution": "NOT_ATTEMPTED", "data_initialization": "NOT_RUN", "business_dml": "NOT_RUN", "test_agent": "NOT_RUN"}
    try:
        snapshot = AcceptedBaseline(project).verify()
        write_json(output / "inputs/baseline_inspection.json", snapshot.evidence)
        result["completed_steps"].append("ACCEPTED_BASELINE_VERIFIED")
        lifecycle = bootstrap.prepare_instance()
        write_json(output / "environment/localdb_instance.json", lifecycle)
        result["completed_steps"].append("LOCALDB_CREATED_STARTED_VERIFIED")
        database = bootstrap.create_database(lifecycle)
        write_json(output / "environment/database_creation.json", database)
        result["completed_steps"].extend(["MASTER_CONNECTION_VERIFIED", "DATABASE_CREATED_VERIFIED"])
        request = prepare_request(AcceptedBaseline(project), "localdb-live-20261020-r001")
        write_json(output / "handoff/request.json", request.as_dict())
        live_authorization = LiveAuthorization(authorization_evidence_sha256=digest)
        backend = LivePyodbcBackend(authorization_sha256=digest, lifecycle_evidence=lifecycle)
        agent = LiveSQLServerAgent(AcceptedBaseline(project), TargetProfile(), backend,
            ReceiptStore(output / "handoff/journal"), live_authorization)
        result["ddl_execution"] = "UNKNOWN"
        receipt = agent.execute(request)
        result["ddl_execution"] = receipt.get("outcome", "UNKNOWN")
        write_json(output / "handoff/live_receipt.json", receipt)
        if receipt.get("status") == "LIVE_PASS":
            result["status"] = "LIVE_PASS"
            result["completed_steps"].extend(["APPROVED_DDL_EXECUTED", "SCHEMA_MATCH", "ALL_TABLES_EMPTY"])
        else:
            result["errors"] = receipt.get("errors", [])
    except AgentError as exc:
        result["errors"].append({"code": exc.code, "message": exc.message})
    except Exception:
        result["errors"].append({"code": "UNEXPECTED_FAILURE", "message": "The run stopped; private execution details are not published."})
    finally:
        result.update(finished_at_utc=now(), instance_created=bootstrap.instance_created,
            instance_started=bootstrap.instance_started, connection_attempted=bootstrap.connection_attempted,
            master_connected=bootstrap.master_connected, master_identity_verified=bootstrap.master_identity_verified,
            database_creation_attempted=bootstrap.database_creation_attempted, database_created=bootstrap.database_created)
        write_json(output / "environment/bootstrap_events.json", bootstrap.events)
        write_json(output / "live_result.json", result)
        write_json(claim, {"state": "COMPLETED" if result["status"] == "LIVE_PASS" else "STOPPED_REVIEW_REQUIRED",
            "authorization_sha256": digest, "result_sha256": hashlib.sha256((output/"live_result.json").read_bytes()).hexdigest()})
    return 0 if result["status"] == "LIVE_PASS" else 1
