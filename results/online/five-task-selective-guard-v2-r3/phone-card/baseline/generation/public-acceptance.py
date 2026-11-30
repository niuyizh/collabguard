import pytest

from dirty_equals import IsPhoneNumber, IsCreditCard


def test_is_phone_number_public_contract():
    # generic
    assert '+1-555-123-4567' == IsPhoneNumber()
    assert '555-123-4567' == IsPhoneNumber()
    assert repr(IsPhoneNumber()) == 'IsPhoneNumber(*)'
    # non-strings rejected
    assert 5551234567 != IsPhoneNumber()
    assert None != IsPhoneNumber()
    # country specific, case-insensitive
    assert '555-123-4567' == IsPhoneNumber('US')
    assert '+1-555-123-4567' == IsPhoneNumber('US')
    assert '020 7946 0958' == IsPhoneNumber('GB')
    assert '+44 20 7946 0958' == IsPhoneNumber('gb')
    assert repr(IsPhoneNumber('US')) == "IsPhoneNumber('US')"
    # cross-country rejection
    assert '555-123-4567' != IsPhoneNumber('GB')
    assert '020 7946 0958' != IsPhoneNumber('US')
    # malformed US national (11 digits, no country code)
    assert '555-123-45678' != IsPhoneNumber('US')
    # unknown country falls back to generic international
    assert '+33 1 23 45 67 89' == IsPhoneNumber('FR')


def test_is_credit_card_public_contract():
    # valid Visa test number
    assert '4111111111111111' == IsCreditCard()
    assert 4111111111111111 == IsCreditCard()
    assert '4111 1111 1111 1111' == IsCreditCard()
    # Luhn failure
    assert '4111111111111112' != IsCreditCard()
    # issuer matching, case-sensitive
    assert '4111111111111111' == IsCreditCard('Visa')
    assert '4111111111111111' != IsCreditCard('Mastercard')
    assert '4111111111111111' != IsCreditCard('visa')
    assert '5555555555554444' == IsCreditCard('Mastercard')
    assert '378282246310005' == IsCreditCard('AmericanExpress')
    assert '378282246310005' != IsCreditCard('Visa')
