"""GST registration facts that any Indian invoice parser can share."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Final

__all__ = ["GSTIN_PATTERN", "GST_STATE_CODES", "state_from_gstin"]

# The official GST state codes (the first two digits of every GSTIN), 01-38 and 97, as listed
# by the GST Network. Codes 25 and 28 belong to registrations made before the 2020 merger of
# Daman and Diu with Dadra and Nagar Haveli and the 2014 division of Andhra Pradesh; they are
# still valid on older registrations.
GST_STATE_CODES: Final[Mapping[str, str]] = {
    "01": "Jammu and Kashmir",
    "02": "Himachal Pradesh",
    "03": "Punjab",
    "04": "Chandigarh",
    "05": "Uttarakhand",
    "06": "Haryana",
    "07": "Delhi",
    "08": "Rajasthan",
    "09": "Uttar Pradesh",
    "10": "Bihar",
    "11": "Sikkim",
    "12": "Arunachal Pradesh",
    "13": "Nagaland",
    "14": "Manipur",
    "15": "Mizoram",
    "16": "Tripura",
    "17": "Meghalaya",
    "18": "Assam",
    "19": "West Bengal",
    "20": "Jharkhand",
    "21": "Odisha",
    "22": "Chhattisgarh",
    "23": "Madhya Pradesh",
    "24": "Gujarat",
    "25": "Daman and Diu",
    "26": "Dadra and Nagar Haveli and Daman and Diu",
    "27": "Maharashtra",
    "28": "Andhra Pradesh",
    "29": "Karnataka",
    "30": "Goa",
    "31": "Lakshadweep",
    "32": "Kerala",
    "33": "Tamil Nadu",
    "34": "Puducherry",
    "35": "Andaman and Nicobar Islands",
    "36": "Telangana",
    "37": "Andhra Pradesh",
    "38": "Ladakh",
    "97": "Other Territory",
}

# A GSTIN as printed: 2-digit state code, 10-character PAN (5 letters, 4 digits, 1 letter),
# entity number, "Z", check character. Upper case only, as issued; parsers use this same
# pattern so a value they accept always has a derivable state code.
GSTIN_PATTERN = re.compile(r"(?P<state>\d{2})[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]")


def state_from_gstin(gstin: str | None) -> str | None:
    """The state a GSTIN is registered in, from its state code; ``None`` for no GSTIN, a
    malformed one, or a code missing from the official table. Never guessed otherwise."""
    if gstin is None:
        return None
    match = GSTIN_PATTERN.fullmatch(gstin)
    return None if match is None else GST_STATE_CODES.get(match["state"])
