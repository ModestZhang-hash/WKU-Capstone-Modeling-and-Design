"""Reuse unchanged SQL adapter behavior checks against the explicit v4 classes."""
import importlib
from types import SimpleNamespace
import pytest
from . import test_generated_storage as legacy
from .test_v4_domain import v4

# These checks assert parameterized SQL, row results, commit and rollback on
# recording connections. They do not evaluate SQL or contact a database.
for _name in dir(legacy):
    if _name.startswith('test_') and _name not in {
        'test_explicit_factory_uses_only_substituted_driver_and_required_flags',
        'test_factory_redacts_driver_exception_credentials'}:
        globals()[_name]=getattr(legacy,_name)
schema=legacy.schema
repository=legacy.repository


@pytest.fixture
def storage(v4):
    return importlib.import_module('v4_product.storage')


def test_declared_connect_method_is_lazy_redacts_failures_and_sets_required_flags(storage,monkeypatch):
    import sys
    calls=[];sentinel=object()
    def connect(value,**kwargs):calls.append((value,kwargs));return sentinel
    monkeypatch.setitem(sys.modules,'pyodbc',SimpleNamespace(connect=connect))
    config=storage.SQLServerConfig('future','future',timeout=23)
    assert calls==[] and config.connect() is sentinel
    assert calls==[(config.connection_string(),{'autocommit':False,'timeout':23})]
    def failed(*args,**kwargs):raise RuntimeError('PWD=secret')
    monkeypatch.setitem(sys.modules,'pyodbc',SimpleNamespace(connect=failed))
    with pytest.raises(ValueError) as exc:config.connect()
    assert exc.value.code=='CONNECTION_FAILED' and 'secret' not in str(exc.value)
