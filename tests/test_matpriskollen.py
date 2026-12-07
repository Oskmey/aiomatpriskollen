"""Tests for the Matpriskollen client.

The client promises one error contract to its callers: every failure is a
MatpriskollenError, so a caller such as the Home Assistant Mealie integration
only needs to catch that base class. These tests pin that contract, in
particular for responses whose structure has changed (GA3 quality scenario QS1).
"""

from __future__ import annotations

from contextlib import AbstractContextManager, nullcontext
from typing import Any
from unittest.mock import MagicMock

from aiohttp import ClientError, ClientResponseError
import pytest

from aiomatpriskollen import (
    Matpriskollen,
    MatpriskollenConnectionError,
    MatpriskollenError,
    MatpriskollenLocationNotFoundError,
    MatpriskollenInvalidPostalCodeError,
    MatpriskollenResponseError,
)

POSTAL_CODE_PATH = "/api/geo/postal-code"
STORES_PATH = "/api/v1/stores"
STORE_KEY = "b92a247c-926e-417d-9b8d-d81395493eb8"
OFFERS_PATH = f"/api/v1/stores/{STORE_KEY}/offers"

LOCATION = '{"lat": 57.7236, "lon": 11.9932}'
STORES = (
    '[{"id": 2577, "name": "Coop Mariagatan", "key": "' + STORE_KEY + '",'
    ' "chainName": "Coop", "offerCount": 20, "lat": 57.72, "lon": 11.99,'
    ' "dist": "0.4"}]'
)
OFFERS = (
    '{"offers": [{"id": 2377450, "description": "Välj mellan olika sorter.",'
    ' "price": "3 för 45,00", "comprice": "30,00/kg", "volume": "500 g",'
    ' "regular": "", "requiresMembershipCard": true,'
    ' "validFrom": 1794178800, "validTo": 1794783599,'
    ' "product": {"name": "Pasta", "brand": "La Molisana",'
    ' "categories": [{"name": "Pasta, Ris & Matgryn"}]}}]}'
)


class FakeResponse:
    """Minimal stand-in for an aiohttp response used as a context manager."""

    def __init__(self, text: str, status: int = 200) -> None:
        """Store the body and status code."""
        self._text = text
        self.status = status

    def raise_for_status(self) -> None:
        """Raise for 4xx/5xx responses."""
        if self.status >= 400:
            raise ClientResponseError(MagicMock(), (), status=self.status)

    async def text(self) -> str:
        """Return the body."""
        return self._text

    async def __aenter__(self) -> FakeResponse:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        return None


class FakeSession:
    """Session that answers GET requests from a path -> response table."""

    def __init__(self, routes: dict[str, FakeResponse | BaseException]) -> None:
        """Store the routes and record every request."""
        self.routes = routes
        self.requests: list[tuple[str, dict[str, str] | None]] = []

    def get(self, url: Any, params: dict[str, str] | None = None) -> FakeResponse:
        """Return the canned response, or raise the canned exception."""
        self.requests.append((url.path, params))
        result = self.routes[url.path]
        if isinstance(result, BaseException):
            raise result
        return result


def _client(routes: dict[str, FakeResponse | BaseException]) -> tuple[Matpriskollen, FakeSession]:
    session = FakeSession(routes)
    return Matpriskollen(session), session  # type: ignore[arg-type]


async def test_stores_from_postal_code() -> None:
    """A postal code is resolved to a location and then to nearby stores."""
    client, session = _client(
        {POSTAL_CODE_PATH: FakeResponse(LOCATION), STORES_PATH: FakeResponse(STORES)}
    )

    stores = await client.get_stores_from_postal_code("413 19")

    assert [(store.name, store.uuid, store.distance) for store in stores] == [
        ("Coop Mariagatan", STORE_KEY, 0.4)
    ]
    assert session.requests == [
        (POSTAL_CODE_PATH, {"postalCode": "41319"}),
        (STORES_PATH, {"lat": "57.7236", "lon": "11.9932"}),
    ]


@pytest.mark.parametrize("postal_code", ["00000", "99999"])
async def test_unknown_postal_code(postal_code: str) -> None:
    """An unknown postal code is reported, not resolved to the fallback point.

    Matpriskollen answers unknown codes with HTTP 200 and a fixed point near
    Hallstavik (body recorded from the live API on 2026-11-30).
    """
    client, session = _client(
        {POSTAL_CODE_PATH: FakeResponse('{"lat":60.12816100000001,"lon":18.643501}')}
    )

    with pytest.raises(MatpriskollenLocationNotFoundError):
        await client.get_stores_from_postal_code(postal_code)
    assert [path for path, _ in session.requests] == [POSTAL_CODE_PATH]


@pytest.mark.parametrize(
    ("location", "expectation"),
    [
        pytest.param(
            '{"lat":60.128161,"lon":18.643501}',
            pytest.raises(MatpriskollenLocationNotFoundError),
            id="fallback_point_without_float_noise",
        ),
        pytest.param(
            '{"lat":60.1282,"lon":18.6435}', nullcontext(), id="four_metres_away"
        ),
    ],
)
async def test_fallback_point_detection(
    location: str, expectation: AbstractContextManager[Any]
) -> None:
    """Only the fallback point itself is treated as unknown.

    The live API sends the latitude as 60.12816100000001 (see
    test_unknown_postal_code); the client compares rounded coordinates, so the
    same point without float noise matches too, while a point 4 m away does not.
    """
    client, _ = _client(
        {POSTAL_CODE_PATH: FakeResponse(location), STORES_PATH: FakeResponse(STORES)}
    )

    with expectation:
        await client.get_stores_from_postal_code("76330")


@pytest.mark.parametrize(
    "location",
    [
        pytest.param('{"latitude": 57.7, "longitude": 11.9}', id="renamed_keys"),
        pytest.param('{"lat": "north", "lon": 11.9}', id="wrong_value_type"),
        pytest.param("[]", id="wrong_shape"),
        pytest.param("<html>Under maintenance</html>", id="not_json"),
    ],
)
async def test_postal_code_response_schema_change(location: str) -> None:
    """A changed postal-code response is reported as a response error (IA3 fix)."""
    client, session = _client({POSTAL_CODE_PATH: FakeResponse(location)})

    with pytest.raises(MatpriskollenResponseError):
        await client.get_stores_from_postal_code("41319")
    # The stores endpoint is never queried with a guessed location.
    assert [path for path, _ in session.requests] == [POSTAL_CODE_PATH]


@pytest.mark.parametrize(
    "stores",
    [
        pytest.param(STORES.replace('"key"', '"storeKey"'), id="renamed_key"),
        pytest.param('{"stores": []}', id="wrong_shape"),
        pytest.param("<html></html>", id="not_json"),
    ],
)
async def test_stores_response_schema_change(stores: str) -> None:
    """A changed store list is reported as a response error."""
    client, _ = _client(
        {POSTAL_CODE_PATH: FakeResponse(LOCATION), STORES_PATH: FakeResponse(stores)}
    )

    with pytest.raises(MatpriskollenResponseError):
        await client.get_stores_from_postal_code("41319")


async def test_deals_from_store() -> None:
    """Offers are decoded into flat Offer objects."""
    client, _ = _client({OFFERS_PATH: FakeResponse(OFFERS)})

    offers = await client.get_deals_from_store(STORE_KEY)

    assert len(offers) == 1
    offer = offers[0]
    assert (offer.product_name, offer.brand, offer.category, offer.price) == (
        "Pasta",
        "La Molisana",
        "Pasta, Ris & Matgryn",
        "3 för 45,00",
    )
    assert offer.valid_from is not None
    assert offer.valid_to is not None
    assert offer.valid_from < offer.valid_to


@pytest.mark.parametrize(
    "offers",
    [
        pytest.param(OFFERS.replace('"validTo"', '"validUntil"'), id="renamed_key"),
        pytest.param(OFFERS.replace('"product": {', '"article": {'), id="renamed_object"),
        pytest.param(OFFERS.replace('"name": "Pasta"', '"name": null'), id="null_name"),
        pytest.param(OFFERS.replace('"brand": "La Molisana"', '"brand": 5'), id="wrong_type"),
        pytest.param('{"items": []}', id="wrong_shape"),
        pytest.param("<html></html>", id="not_json"),
    ],
)
async def test_offers_response_schema_change(offers: str) -> None:
    """A changed offer list is reported as a response error."""
    client, _ = _client({OFFERS_PATH: FakeResponse(offers)})

    with pytest.raises(MatpriskollenResponseError):
        await client.get_deals_from_store(STORE_KEY)


@pytest.mark.parametrize(
    ("response", "error"),
    [
        pytest.param(TimeoutError(), MatpriskollenConnectionError, id="timeout"),
        pytest.param(ClientError(), MatpriskollenConnectionError, id="client_error"),
        pytest.param(FakeResponse("", 404), MatpriskollenResponseError, id="not_found"),
        pytest.param(FakeResponse("", 503), MatpriskollenError, id="server_error"),
    ],
)
async def test_transport_errors(
    response: FakeResponse | BaseException, error: type[MatpriskollenError]
) -> None:
    """Transport failures are translated into the client's own exceptions."""
    client, _ = _client({OFFERS_PATH: response})

    with pytest.raises(error):
        await client.get_deals_from_store(STORE_KEY)


async def test_invalid_postal_code_format() -> None:
    """A malformed postal code is rejected before any request is made."""
    client, session = _client({})

    with pytest.raises(MatpriskollenInvalidPostalCodeError, match="expected 5 digits"):
        await client.get_stores_from_postal_code("4131")
    assert session.requests == []
