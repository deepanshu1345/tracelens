import pytest

from tracelens.providers import FakeProvider, FallbackProvider, Route, UpstreamError

PAYLOAD = {"model": "gpt-4o", "messages": [{"role": "user", "content": "hi"}]}


class Scripted:
    """Fails with each listed status in turn, then answers."""

    def __init__(self, name, *failures):
        self.name = name
        self.failures = list(failures)
        self.models = []
        self.closed = False

    async def complete(self, payload):
        self.models.append(payload["model"])
        if self.failures:
            raise UpstreamError(self.name, "failed", self.failures.pop(0))
        return await FakeProvider().complete(payload)

    async def aclose(self):
        self.closed = True


async def test_a_healthy_primary_is_used_once_and_the_backup_never():
    primary, backup = Scripted("primary"), Scripted("backup")

    response = await FallbackProvider([Route(primary), Route(backup)]).complete(PAYLOAD)

    assert response["tracelens"] == {"provider": "primary", "model": "gpt-4o", "fallback_count": 0}
    assert (len(primary.models), len(backup.models)) == (1, 0)


async def test_one_failure_is_retried_on_the_same_provider():
    primary, backup = Scripted("primary", 503), Scripted("backup")

    response = await FallbackProvider([Route(primary), Route(backup)]).complete(PAYLOAD)

    assert response["tracelens"]["provider"] == "primary"
    assert (len(primary.models), len(backup.models)) == (2, 0)


@pytest.mark.parametrize("status", [None, 429, 500, 503, 529, 200])
async def test_a_second_failure_moves_to_the_backup_and_its_model(status):
    primary, backup = Scripted("primary", status, status), Scripted("backup")

    response = await FallbackProvider(
        [Route(primary), Route(backup, model="claude-sonnet-5-5")]
    ).complete(PAYLOAD)

    assert response["tracelens"] == {
        "provider": "backup",
        "model": "claude-sonnet-5-5",
        "fallback_count": 1,
    }
    assert backup.models == ["claude-sonnet-5-5"]


@pytest.mark.parametrize("status", [400, 401, 404, 422])
async def test_a_rejected_request_is_neither_retried_nor_passed_on(status):
    primary, backup = Scripted("primary", status), Scripted("backup")

    with pytest.raises(UpstreamError) as caught:
        await FallbackProvider([Route(primary), Route(backup)]).complete(PAYLOAD)

    assert caught.value.status_code == status
    assert (len(primary.models), len(backup.models)) == (1, 0)


async def test_when_every_provider_fails_the_last_error_is_raised():
    routes = [Route(Scripted("primary", 500, 500)), Route(Scripted("backup", 503, 503))]

    with pytest.raises(UpstreamError) as caught:
        await FallbackProvider(routes).complete(PAYLOAD)

    assert caught.value.provider == "backup"


async def test_closing_closes_every_provider_that_can_be_closed():
    primary = Scripted("primary")

    await FallbackProvider([Route(primary), Route(FakeProvider())]).aclose()

    assert primary.closed
