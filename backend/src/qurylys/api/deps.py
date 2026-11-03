"""FastAPI dependencies; tests override these."""

from functools import lru_cache

from qurylys.core.config import get_settings
from qurylys.jobs.dispatch import Enqueuer, enqueue_process_document
from qurylys.storage import LocalStorage, Storage


@lru_cache
def _storage() -> LocalStorage:
    return LocalStorage(get_settings().storage_root)


def get_storage() -> Storage:
    return _storage()


def get_enqueuer() -> Enqueuer:
    return enqueue_process_document
