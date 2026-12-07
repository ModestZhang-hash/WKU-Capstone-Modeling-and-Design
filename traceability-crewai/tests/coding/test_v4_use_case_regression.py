"""Existing external behavior expectations run against the actual v4 service.

Only the two old internal-module API tests are replaced by dedicated v4 domain
and collaboration tests. The other test bodies and literal expectations remain
unchanged; fixtures inject the new class, not a legacy facade.
"""
from datetime import datetime
import pytest
from . import test_generated_app as legacy
from .test_v4_domain import v4
from .fakes import MemoryRepository,SequenceClock,SequenceIds

for _name in dir(legacy):
    if _name.startswith('test_') and _name not in {
        'test_validation_uses_request_scoped_rule_once',
        'test_timestamp_rejects_invalid_gregorian_components'}:
        globals()[_name]=getattr(legacy,_name)


@pytest.fixture
def system(v4):
    repo=MemoryRepository();repo.seed_lookups();repo.seed_stakeholder('owner');repo.seed_stakeholder('editor')
    clock=SequenceClock(datetime(2026,10,19,13,42),datetime(2026,10,20,14,43),datetime(2026,10,21,15,44),datetime(2026,10,22,16,45))
    app=v4.TraceabilityApplicationService(repo,clock=clock,id_factory=SequenceIds())
    return app,repo,v4.DomainError
