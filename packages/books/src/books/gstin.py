"""GSTIN shape, checksum and state codes.

A GSTIN is 15 characters:

    27  AAPFU0939F  1  Z  V
    |   |           |  |  +-- check character (mod-36 checksum over the first 14)
    |   |           |  +----- always "Z" today
    |   |           +-------- entity number for this PAN in this state (1-9, then A-Z)
    |   +-------------------- the holder's PAN (5 letters, 4 digits, 1 letter)
    +------------------------ state code

The books store any GSTIN that has the right *shape*, because real books contain typos:
a wrong check character is exactly the kind of error later topics must find. Use
`is_valid_gstin` to test the checksum as well.
"""

import re

GSTIN_PATTERN = r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$"
_GSTIN_RE = re.compile(GSTIN_PATTERN)
_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

STATES: dict[str, str] = {
    "06": "Haryana",
    "07": "Delhi",
    "08": "Rajasthan",
    "09": "Uttar Pradesh",
    "19": "West Bengal",
    "23": "Madhya Pradesh",
    "24": "Gujarat",
    "27": "Maharashtra",
    "29": "Karnataka",
    "32": "Kerala",
    "33": "Tamil Nadu",
    "36": "Telangana",
}


def has_gstin_shape(value: str) -> bool:
    """True if `value` looks like a GSTIN. Does not check the check character."""
    return _GSTIN_RE.fullmatch(value) is not None


def check_character(first14: str) -> str:
    """The GSTIN check character for the first 14 characters.

    Each character's value (0-9, A-Z as 10-35) is multiplied by 1 or 2 alternately;
    each product contributes its base-36 quotient plus remainder; the check
    character brings the total up to a multiple of 36.
    """
    if len(first14) != 14:
        raise ValueError(f"expected 14 characters, got {len(first14)}")
    total = 0
    for position, char in enumerate(first14):
        product = _ALPHABET.index(char) * (2 if position % 2 else 1)
        total += product // 36 + product % 36
    return _ALPHABET[(36 - total % 36) % 36]


def is_valid_gstin(value: str) -> bool:
    """True if `value` has a GSTIN's shape, a known state code and a correct check character."""
    return (
        has_gstin_shape(value) and value[:2] in STATES and check_character(value[:14]) == value[14]
    )


def state_code(gstin: str) -> str:
    """The two-digit state code a GSTIN is registered in."""
    return gstin[:2]
