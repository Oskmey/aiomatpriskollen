# aiomatpriskollen

An asynchronous Python client for the Matpriskollen API to fetch grocery stores, deals and offers.
It is used by the Home Assistant Mealie integration to rank recipes by local grocery promotions.

## Usage

```python
import asyncio

from aiohttp import ClientSession

from aiomatpriskollen import (
    Matpriskollen,
    MatpriskollenError,
    MatpriskollenInvalidPostalCodeError,
)


async def main(postal_code: str) -> None:
    async with ClientSession() as session:
        client = Matpriskollen(session)
        try:
            stores = await client.get_stores_from_postal_code(postal_code)
            if not stores:
                print("No stores near this postal code")

            for store in stores:
                offers = await client.get_deals_from_store(store.uuid)
                print(f"{store.name}, {store.distance} km away: {len(offers)} offers")
        except MatpriskollenInvalidPostalCodeError:
            print("A Swedish postal code has five digits")
        except MatpriskollenError as err:
            print(f"Could not fetch promotions: {err}")


asyncio.run(main("41319"))
```

## Error contract

Callers only need to catch `MatpriskollenError`. Its subclasses tell why a call failed:

| Exception | Raised when |
| --- | --- |
| `MatpriskollenConnectionError` | The request timed out or the connection failed. |
| `MatpriskollenLocationNotFoundError` | Matpriskollen does not know the postal code. It answers such codes with HTTP 200 and a fixed fallback point (60.128161, 18.643501), which the client recognizes. |
| `MatpriskollenInvalidPostalCodeError` | The postal code is not five digits. Raised before any request. |
| `MatpriskollenResponseError` | The API answered 404, or the response could not be decoded into the models (changed key names, wrong types, non-JSON body). |
| `MatpriskollenError` | Any other HTTP error status. |
