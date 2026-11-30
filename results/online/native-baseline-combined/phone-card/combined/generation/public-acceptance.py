import pytest


def test_is_phone_number_public():
    from dirty_equals import IsPhoneNumber

    assert '+1-555-123-4567' == IsPhoneNumber()
    assert '555-123-4567' == IsPhoneNumber('US')
    assert '+1-555-123-4567' == IsPhoneNumber('US')
    assert '020 7946 0958' == IsPhoneNumber('GB')
    assert '+44 20 7946 0958' == IsPhoneNumber('GB')
    assert '020 7946 0958' == IsPhoneNumber('gb')
    assert '555-123-4567' != IsPhoneNumber('GB')
    assert '020 7946 0958' != IsPhoneNumber('US')
    assert 5551234567 != IsPhoneNumber()
    assert None != IsPhoneNumber()
    assert '+33 1 23 45 67 89' == IsPhoneNumber('FR')
    assert repr(IsPhoneNumber()) == 'IsPhoneNumber(*)'
    assert repr(IsPhoneNumber('US')) == "IsPhoneNumber('US')"


def test_is_credit_card_public():
    from dirty_equals import IsCreditCard

    assert '4242424242424242' == IsCreditCard()
    assert '4242 4242 4242 4242' == IsCreditCard()
    assert 4242424242424242 == IsCreditCard()
    assert '4242424242424242' == IsCreditCard('Visa')
    assert '5555555555554444' == IsCreditCard('Mastercard')
    assert '378282246310005' == IsCreditCard('AmericanExpress')
    assert '4242424242424242' != IsCreditCard('Mastercard')
    assert '4242424242424241' != IsCreditCard()
    assert '4242424242424242' != IsCreditCard('visa')
