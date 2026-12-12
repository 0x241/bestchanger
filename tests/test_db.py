import pytest

from scanner.config import database_url
from scanner.db import (
    get_active_exchangers,
    get_existing_platform_and_waf,
    insert_exchanger,
    mark_checked,
    update_platform_and_waf,
    _query,
)
from scanner.migrate import migrate

ACTIVE = 910001
INACTIVE = 910002


def _local_database():
    url = database_url()
    return "127.0.0.1" in url or "localhost" in url


pytestmark = pytest.mark.skipif(
    not _local_database(),
    reason="database tests run only against localhost",
)


def _cleanup():
    _query("DELETE FROM exchangers WHERE id IN (%s, %s)", (ACTIVE, INACTIVE))


@pytest.fixture
def rows():
    migrate()
    _cleanup()
    insert_exchanger(ACTIVE, "active", "https://active.example", 0, 1, "")
    insert_exchanger(INACTIVE, "inactive", "https://inactive.example", 0, 0, "")
    yield
    _cleanup()


def test_schema_applies_twice():
    migrate()
    migrate()


def test_active_filter_and_version(rows):
    found = [row[0] for row in get_active_exchangers(after_id=ACTIVE - 1)]
    assert ACTIVE in found
    assert INACTIVE not in found

    update_platform_and_waf(ACTIVE, "premiumexchanger", "Cloudflare", "2.7")
    platform, waf, version = get_existing_platform_and_waf(ACTIVE)
    assert (platform, waf, version) == ("premiumexchanger", "Cloudflare", "2.7")

    mark_checked(ACTIVE, "waf")
    fresh = [row[0] for row in get_active_exchangers(after_id=ACTIVE - 1, stage="waf", max_age_hours=24)]
    assert ACTIVE not in fresh
