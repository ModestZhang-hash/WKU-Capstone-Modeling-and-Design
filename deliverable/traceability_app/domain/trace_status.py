from enum import Enum

class TraceStatus(Enum):
    PROPOSED = 'PROPOSED'
    VALID = 'VALID'
    BROKEN = 'BROKEN'
    OBSOLETE = 'OBSOLETE'
