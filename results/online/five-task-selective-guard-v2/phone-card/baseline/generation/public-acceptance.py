import pytest

from dirty_equals import IsCreditCard, IsPhoneNumber


def test_public_is_phone_number():
    assert '555-123-4567' == IsPhoneNumber()
    assert '+1-555-123-4567' == IsPhoneNumber()
    assert '555-123-4567' == IsPhoneNumber('US')
    assert '+1-555-123-4567' == IsPhoneNumber('US')
    assert '020 7946 0958' == IsPhoneNumber('GB')
    assert '+44 20 7946 0958' == IsPhoneNumber('GB')
    assert '020 7946 0958' == IsPhoneNumber('gb')
    assert '+33 1 23 45 67 89' == IsPhoneNumber('FR')
    assert repr(IsPhoneNumber()) == "IsPhoneNumber(*)"
    assert repr(IsPhoneNumber('US')) == "IsPhoneNumber('US')"
    # negative / boundary cases
    assert '555-123-4567' != IsPhoneNumber('GB')
    assert '020 7946 0958' != IsPhoneNumber('US')
    assert 5551234567 != IsPhoneNumber()
    assert None != IsPhoneNumber()
    assert '555-123-4567' != IsPhoneNumber('FR')


def test_public_is_credit_card():
    assert '4111111111111111' == IsCreditCard()
    assert '4111 1111 1111 1111' == IsCreditCard()
    assert 4111111111111111 == IsCreditCard()
    assert '4111111111111111' == IsCreditCard('Visa')
    assert '5555555555554444' == IsCreditCard('Mastercard')
    assert '378282246310005' == IsCreditCard('AmericanExpress')
    # negative / boundary cases
    assert '4111111111111112' != IsCreditCard()
    assert '5555555555554444' != IsCreditCard('Visa')
    assert '4111111111111111' != IsCreditCard('visa')
    assert 'not-a-card' != IsCreditCard()
