from datetime import timedelta

import pytest

from security import TokenAbsent, TokenExpired, TokenInvalid, create_access_token, decode_token


def test_valid_token_round_trip():
    assert decode_token(create_access_token("a@b.c", "reader"))["sub"] == "a@b.c"


def test_each_failure_has_its_own_error():
    with pytest.raises(TokenAbsent):
        decode_token(None)
    with pytest.raises(TokenExpired):
        decode_token(create_access_token("a@b.c", "reader", expires_delta=timedelta(seconds=-1)))
    with pytest.raises(TokenInvalid):
        decode_token(create_access_token("a@b.c", "reader") + "x")
