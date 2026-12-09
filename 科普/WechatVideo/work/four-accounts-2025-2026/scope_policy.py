"""Shared local-calendar scope policy for four-account collection."""
import os
from datetime import date,datetime
from zoneinfo import ZoneInfo

def effective_through(config,as_of=None):
    """Explicit as-of is reproducible; default never precedes original cutoff."""
    requested=as_of if as_of is not None else os.environ.get('WECHAT_PUBLIC_AS_OF')
    if requested:
        return requested if isinstance(requested,date) else date.fromisoformat(str(requested))
    initial=date.fromisoformat(config['collect_through'])
    return max(initial,datetime.now(ZoneInfo('America/New_York')).date())
