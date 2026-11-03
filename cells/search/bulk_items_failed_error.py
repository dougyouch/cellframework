from collections.abc import Sequence
from typing import Any


class BulkItemsFailedError(Exception):
    """Elasticsearch accepted a bulk request but rejected some of its items.

    A bulk call answers 200 even when items fail, so a caller that ignored the response would
    believe every document was stored. `failures` holds the rejected items as Elasticsearch
    reported them.
    """

    def __init__(self, failures: Sequence[dict[str, Any]]):
        super().__init__(f"{len(failures)} bulk items were rejected")
        self.failures = list(failures)
