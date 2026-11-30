import pytest


def test_is_phone_number_public():
    from dirty_equals import IsPhoneNumber

    # generic
    assert '+1-555-123-4567' == IsPhoneNumber()
    assert '555-123-4567' == IsPhoneNumber()
    assert '020 7946 0958' == IsPhoneNumber()
    assert '+44 20 7946 0958' == IsPhoneNumber()
    # non-strings rejected
    assert 5551234567 != IsPhoneNumber()
    assert None != IsPhoneNumber()
    assert ['555-123-4567'] != IsPhoneNumber()
    # country specific
    assert '555-123-4567' == IsPhoneNumber('US')
    assert '+1-555-123-4567' == IsPhoneNumber('US')
    assert '020 7946 0958' == IsPhoneNumber('GB')
    assert '+44 20 7946 0958' == IsPhoneNumber('GB')
    # case-insensitive country codes
    assert '020 7946 0958' == IsPhoneNumber('gb')
    # cross-country rejection
    assert '555-123-4567' != IsPhoneNumber('GB')
    assert '020 7946 0958' != IsPhoneNumber('US')
    # malformed: 11 digits without proper country code for US
    assert '55512345678' != IsPhoneNumber('US')
    # unknown country falls back to generic international
    assert '+33 1 23 45 67 89' == IsPhoneNumber('FR')
    # repr
    assert repr(IsPhoneNumber()) == 'IsPhoneNumber(*)'
    assert repr(IsPhoneNumber('US')) == "IsPhoneNumber('US')"


def test_is_credit_card_public():
    from dirty_equals import IsCreditCard

    # valid Visa (Luhn-valid test number)
    assert '4111111111111111' == IsCreditCard()
    assert 4111111111111111 == IsCreditCard()
    # invalid Luhn
    assert '4111111111111112' != IsCreditCard()
    # issuer-specific
    assert '4111111111111111' == IsCreditCard('Visa')
    assert '4111111111111111' != IsCreditCard('Mastercard')
    assert '5555555555554444' == IsCreditCard('Mastercard')
    assert '378282246310005' == IsCreditCard('AmericanExpress')
    # issuer names are case-sensitive
    assert '4111111111111111' != IsCreditCard('visa')
    # non-numeric input rejected
    assert 'not a card' != IsCreditCard()
    assert None != IsCreditCard()
