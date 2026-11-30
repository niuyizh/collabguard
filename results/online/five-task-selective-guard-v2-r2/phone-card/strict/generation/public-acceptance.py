import pytest


def test_is_phone_number_public():
    from dirty_equals import IsPhoneNumber

    # generic
    assert '+1-555-123-4567' == IsPhoneNumber()
    assert '555-123-4567' == IsPhoneNumber()
    assert repr(IsPhoneNumber()) == "IsPhoneNumber(*)"
    # non-strings rejected
    assert 1234567890 != IsPhoneNumber()
    assert None != IsPhoneNumber()
    assert ['555-123-4567'] != IsPhoneNumber()
    # US
    assert '555-123-4567' == IsPhoneNumber('US')
    assert '+1-555-123-4567' == IsPhoneNumber('US')
    assert '5551234567' == IsPhoneNumber('US')
    assert '55512345678' != IsPhoneNumber('US')  # 11 digits, no +1
    assert repr(IsPhoneNumber('US')) == "IsPhoneNumber('US')"
    # GB, case-insensitive
    assert '020 7946 0958' == IsPhoneNumber('GB')
    assert '+44 20 7946 0958' == IsPhoneNumber('GB')
    assert '020 7946 0958' == IsPhoneNumber('gb')
    # cross-country rejection
    assert '555-123-4567' != IsPhoneNumber('GB')
    assert '020 7946 0958' != IsPhoneNumber('US')
    # unknown country -> generic international
    assert '+33 1 23 45 67 89' == IsPhoneNumber('FR')
    assert '555-123-4567' != IsPhoneNumber('FR')


def test_is_credit_card_public():
    from dirty_equals import IsCreditCard

    assert '4111111111111111' == IsCreditCard()
    assert '4111 1111 1111 1111' == IsCreditCard()
    assert 4111111111111111 == IsCreditCard()
    assert '4111111111111112' != IsCreditCard()  # Luhn failure
    assert '4111111111111111' == IsCreditCard('Visa')
    assert '4111111111111111' != IsCreditCard('Mastercard')
    assert '5555555555554444' == IsCreditCard('Mastercard')
    assert '378282246310005' == IsCreditCard('AmericanExpress')
    assert '378282246310005' != IsCreditCard('Visa')
    assert '4111111111111111' != IsCreditCard('visa')  # case-sensitive
