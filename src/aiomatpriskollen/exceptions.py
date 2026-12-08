class MatpriskollenError(Exception):
    "Base error"


class MatpriskollenConnectionError(MatpriskollenError):
    "Raised when communication with the API fails."


class MatpriskollenResponseError(MatpriskollenError):
    "Raised when the API returns an invalid response."


class MatpriskollenLocationNotFoundError(MatpriskollenError):
    "Raised when Matpriskollen does not recognize a postal code."

class MatpriskollenInvalidPostalCodeError(MatpriskollenError):
    "Raised before any request when a postal code is not valid."
