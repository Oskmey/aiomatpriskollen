# aiomatpriskollen

An asynchronous Python client for the Matpriskollen API to fetch grocery stores, deals and offers.
It is used by the Home Assistant Mealie integration to rank recipes by local grocery promotions.

## Usage

```python
from aiohttp import ClientSession
from aiomatpriskollen import Matpriskollen, MatpriskollenError

async with ClientSession() as session:
    client = Matpriskollen(session)  # the caller owns the session
    try:
        stores = await client.get_stores_from_postal_code("41319")
        offers = await client.get_deals_from_store(stores[0].uuid)
    except MatpriskollenError:
        ...  # every API failure is a MatpriskollenError
```

`get_stores_from_postal_code` raises `ValueError` before any request when the postal code is not five digits.

## Error contract

Callers only need to catch `MatpriskollenError`. Its subclasses tell why a call failed:

| Exception | Raised when |
| --- | --- |
| `MatpriskollenConnectionError` | The request timed out or the connection failed. |
| `MatpriskollenLocationNotFoundError` | Matpriskollen does not know the postal code. It answers such codes with HTTP 200 and a fixed fallback point (60.128161, 18.643501), which the client recognizes. |
| `MatpriskollenResponseError` | The API answered 404, or the response could not be decoded into the models (changed key names, wrong types, non-JSON body). |
| `MatpriskollenError` | Any other HTTP error status. |
