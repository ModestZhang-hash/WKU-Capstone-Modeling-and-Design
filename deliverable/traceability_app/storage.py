"""SQL Server runtime adapter; author correction of the retained model draft.

Import and construction never connect. The explicit future connection factory
is verified with a substituted driver only; real SQL Server execution is pending.
"""
from __future__ import annotations
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
from .common import DomainError, Repository

def _config_error():
    raise DomainError('INVALID_CONFIGURATION', 'Invalid or incomplete SQL Server configuration')

def _odbc_value(value):
    return '{' + value.replace('}', '}}') + '}'

def _environment_bool(value):
    lowered = value.lower()
    if lowered in {'true', '1', 'yes', 'on'}:
        return True
    if lowered in {'false', '0', 'no', 'off'}:
        return False
    _config_error()

class SQLServerConfig:

    def __init__(self, server: str, database: str, driver: str='ODBC Driver 18 for SQL Server', authentication: str='windows', username: str | None=None, password: str | None=None, encrypt: bool=True, trust_server_certificate: bool=False, timeout: int=10) -> None:
        self.server, self.database, self.driver = (server, database, driver)
        self.authentication, self.username, self.password = (authentication, username, password)
        self.encrypt, self.trust_server_certificate, self.timeout = (encrypt, trust_server_certificate, timeout)
        self.__post_init__()

    def __post_init__(self):
        for value in (self.server, self.database, self.driver):
            if not isinstance(value, str) or not value.strip():
                _config_error()
        if not isinstance(self.authentication, str) or self.authentication not in {'windows', 'sql'}:
            _config_error()
        if type(self.timeout) is not int or self.timeout <= 0:
            _config_error()
        if type(self.encrypt) is not bool or type(self.trust_server_certificate) is not bool:
            _config_error()
        if self.authentication == 'sql':
            for value in (self.username, self.password):
                if not isinstance(value, str) or not value.strip():
                    _config_error()

    @classmethod
    def from_env(cls, prefix: str='TRACEABILITY_SQL_') -> SQLServerConfig:
        try:
            timeout = int(os.environ.get(prefix + 'TIMEOUT', '10'))
        except ValueError:
            _config_error()
        return cls(server=os.environ.get(prefix + 'SERVER', ''), database=os.environ.get(prefix + 'DATABASE', ''), driver=os.environ.get(prefix + 'DRIVER', 'ODBC Driver 18 for SQL Server'), authentication=os.environ.get(prefix + 'AUTHENTICATION', 'windows').lower(), username=os.environ.get(prefix + 'USERNAME'), password=os.environ.get(prefix + 'PASSWORD'), encrypt=_environment_bool(os.environ.get(prefix + 'ENCRYPT', 'true')), trust_server_certificate=_environment_bool(os.environ.get(prefix + 'TRUST_SERVER_CERTIFICATE', 'false')), timeout=timeout)

    def connection_string(self) -> str:
        parts = ['DRIVER=' + _odbc_value(self.driver), 'SERVER=' + _odbc_value(self.server), 'DATABASE=' + _odbc_value(self.database)]
        if self.authentication == 'windows':
            parts.append('Trusted_Connection=yes')
        else:
            parts.extend(['UID=' + _odbc_value(self.username), 'PWD=' + _odbc_value(self.password)])
        parts.extend(['Encrypt=' + ('yes' if self.encrypt else 'no'), 'TrustServerCertificate=' + ('yes' if self.trust_server_certificate else 'no')])
        return ';'.join(parts) + ';'

    def connect(self) -> object:
        try:
            import pyodbc
            return pyodbc.connect(self.connection_string(), autocommit=False, timeout=self.timeout)
        except Exception:
            raise DomainError('CONNECTION_FAILED', 'SQL Server connection could not be established') from None

def _quote_identifier(value):
    if not isinstance(value, str) or not re.fullmatch('[A-Za-z_][A-Za-z0-9_]{0,127}', value):
        raise DomainError('INVALID_IDENTIFIER', 'Invalid schema identifier')
    return '[' + value + ']'

class SQLServerRepository(Repository):

    def __init__(self, connection: object, schema: dict[str, object] | None=None) -> None:
        if getattr(connection, 'autocommit', None) is not False:
            raise DomainError('INVALID_CONFIGURATION', 'Repository requires an existing connection with autocommit=False')
        if schema is None:
            schema = json.loads(Path(__file__).with_name('schema_contract.json').read_text(encoding='utf-8'))
        if not isinstance(schema, dict) or not isinstance(schema.get('tables'), dict):
            raise DomainError('INVALID_CONFIGURATION', 'A valid local schema contract is required')
        self._tables = deepcopy(schema['tables'])
        self._connection = connection
        self._depth = 0
        self._rollback_only = False
        for name, table in self._tables.items():
            _quote_identifier(name)
            columns = table['columns']
            table['column_map'] = {column['name']: column for column in columns}
            if len(table['column_map']) != len(columns) or not table['primary_key']:
                raise DomainError('INVALID_CONFIGURATION', 'Invalid schema columns or primary key')
            for column in columns:
                _quote_identifier(column['name'])
                if column['exact_helper']:
                    _quote_identifier(column['exact_helper'])
            if any((key not in table['column_map'] for key in table['primary_key'])):
                raise DomainError('INVALID_CONFIGURATION', 'Unknown primary-key column')
        self.connection = connection
        self.schema = {'tables': deepcopy(self._tables)}

    def _table(self, name):
        if not isinstance(name, str) or name not in self._tables:
            raise DomainError('INVALID_IDENTIFIER', 'Unknown table')
        return self._tables[name]

    def _validate_value(self, column, value):
        if value is None:
            if not column['nullable']:
                raise DomainError('INVALID_INPUT', 'A non-nullable column cannot be NULL')
            return
        if column['kind'] == 'integer':
            if type(value) is not int or not -2147483648 <= value <= 2147483647:
                raise DomainError('INVALID_INPUT', 'Expected a signed SQL INT')
        elif not isinstance(value, str) or (column['max_chars'] is not None and len(value) > column['max_chars']):
            raise DomainError('INVALID_INPUT', 'Expected text within its source character limit')

    def _validate_fields(self, table, fields):
        if not isinstance(fields, dict) or set(fields) - set(table['column_map']):
            raise DomainError('INVALID_INPUT', 'Fields must be a dictionary of logical schema columns')
        for name, value in fields.items():
            self._validate_value(table['column_map'][name], value)

    def _keys(self, table, keys):
        self._validate_fields(table, keys)
        if set(keys) != set(table['primary_key']):
            raise DomainError('INVALID_INPUT', 'The complete logical primary key is required')

    def _where(self, table, fields):
        clauses, values = ([], [])
        for column in table['columns']:
            name = column['name']
            if name not in fields:
                continue
            quoted = _quote_identifier(name)
            value = fields[name]
            if value is None:
                clauses.append(quoted + ' IS NULL')
            elif column['kind'] == 'string':
                clauses.append('(CONVERT(VARBINARY(MAX), ' + quoted + ') + 0x01) = (CONVERT(VARBINARY(MAX), CAST(? AS NVARCHAR(MAX))) + 0x01)')
                values.append(value)
            else:
                clauses.append(quoted + ' = ?')
                values.append(value)
        return (' AND '.join(clauses), values)

    def _columns(self, table, inserted=False):
        prefix = 'INSERTED.' if inserted else ''
        return ', '.join((prefix + _quote_identifier(c['name']) for c in table['columns']))

    def _query(self, sql, parameters, many=False):
        cursor = self._connection.cursor()
        try:
            cursor.execute(sql, tuple(parameters))
            names = [entry[0] for entry in cursor.description or ()]
            if many:
                return [dict(zip(names, row)) for row in cursor.fetchall()]
            row = cursor.fetchone()
            return None if row is None else dict(zip(names, row))
        finally:
            cursor.close()

    def get(self, table: str, keys: dict[str, object]) -> dict[str, object] | None:
        definition = self._table(table)
        self._keys(definition, keys)
        predicate, values = self._where(definition, keys)
        sql = 'SELECT ' + self._columns(definition) + ' FROM [dbo].' + _quote_identifier(table) + ' WHERE ' + predicate
        return self._query(sql, values)

    def find(self, table: str, filters: dict[str, object] | None=None) -> list[dict[str, object]]:
        definition = self._table(table)
        filters = {} if filters is None else filters
        self._validate_fields(definition, filters)
        predicate, values = self._where(definition, filters)
        sql = 'SELECT ' + self._columns(definition) + ' FROM [dbo].' + _quote_identifier(table)
        if predicate:
            sql += ' WHERE ' + predicate
        order = [_quote_identifier(definition['column_map'][key]['exact_helper'] or key) for key in definition['primary_key']]
        sql += ' ORDER BY ' + ', '.join(order)
        return self._query(sql, values, many=True)

    def insert(self, table: str, row: dict[str, object]) -> dict[str, object]:
        definition = self._table(table)
        self._validate_fields(definition, row)
        if not row:
            raise DomainError('INVALID_INPUT', 'Insert requires logical values')
        for column in definition['columns']:
            if column['identity'] and column['name'] in row:
                raise DomainError('INVALID_INPUT', 'Generated identity cannot be caller-supplied')
            if not column['identity'] and (not column['nullable']) and (column['name'] not in row):
                raise DomainError('INVALID_INPUT', 'Missing required logical column')
        columns = [c['name'] for c in definition['columns'] if c['name'] in row]
        sql = 'INSERT INTO [dbo].' + _quote_identifier(table) + ' (' + ', '.join((_quote_identifier(c) for c in columns)) + ') '
        sql += 'OUTPUT ' + self._columns(definition, inserted=True) + ' VALUES (' + ', '.join(('?' for _ in columns)) + ')'
        result = self._query(sql, [row[c] for c in columns])
        if result is None:
            raise DomainError('STORAGE_ERROR', 'Insert returned no stored row')
        return result

    def update(self, table: str, keys: dict[str, object], changes: dict[str, object]) -> dict[str, object]:
        definition = self._table(table)
        self._keys(definition, keys)
        self._validate_fields(definition, changes)
        if not changes or set(changes) & set(definition['primary_key']):
            raise DomainError('INVALID_INPUT', 'Require editable fields without primary-key mutation')
        if any((definition['column_map'][name]['identity'] for name in changes)):
            raise DomainError('INVALID_INPUT', 'Generated identity cannot change')
        if table == 'trace_evidence' and set(changes) - {'rationale', 'notes', 'modified_by_stakeholder_id', 'ts_modified_at'}:
            raise DomainError('INVALID_INPUT', 'Evidence creation attributes are immutable')
        names = [c['name'] for c in definition['columns'] if c['name'] in changes]
        predicate, keys = self._where(definition, keys)
        sql = 'UPDATE [dbo].' + _quote_identifier(table) + ' SET ' + ', '.join((_quote_identifier(n) + ' = ?' for n in names))
        sql += ' OUTPUT ' + self._columns(definition, inserted=True) + ' WHERE ' + predicate
        result = self._query(sql, [changes[n] for n in names] + keys)
        if result is None:
            raise DomainError('NOT_FOUND', 'The requested row does not exist')
        return result

    def _session_options(self):
        cursor = self._connection.cursor()
        try:
            cursor.execute('SET XACT_ABORT ON; SET ANSI_NULLS ON; SET ANSI_PADDING ON; SET ANSI_WARNINGS ON; SET ARITHABORT ON; SET CONCAT_NULL_YIELDS_NULL ON; SET QUOTED_IDENTIFIER ON; SET NUMERIC_ROUNDABORT OFF; SET TRANSACTION ISOLATION LEVEL SERIALIZABLE;')
        finally:
            cursor.close()

    @contextmanager
    def transaction(self) -> ContextManager[Repository]:
        if getattr(self._connection, 'autocommit', None) is not False:
            raise DomainError('INVALID_CONFIGURATION', 'Transaction requires autocommit=False')
        outer = self._depth == 0
        if outer:
            self._rollback_only = False
            try:
                self._session_options()
            except BaseException:
                self._connection.rollback()
                raise
        self._depth += 1
        completed = False
        try:
            yield self
            completed = True
        except BaseException:
            self._rollback_only = True
            raise
        finally:
            self._depth -= 1
            if outer:
                try:
                    if self._rollback_only:
                        self._connection.rollback()
                        if completed:
                            raise DomainError('TRANSACTION_ROLLBACK_ONLY', 'A nested failure prevented commit')
                    elif completed:
                        try:
                            self._connection.commit()
                        except BaseException:
                            self._connection.rollback()
                            raise
                finally:
                    self._rollback_only = False
