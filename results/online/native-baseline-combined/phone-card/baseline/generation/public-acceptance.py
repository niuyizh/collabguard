import pytest


def test_is_phone_number_public_contract():
    from dirty_equals import IsPhoneNumber

    assert IsPhoneNumber() == '+1-555-123-4567'
    assert IsPhoneNumber() == '555-123-4567'
    assert IsPhoneNumber('US') == '555-123-4567'
    assert IsPhoneNumber('US') == '+1-555-123-4567'
    assert IsPhoneNumber('gb') == '020 7946 0958'
    assert IsPhoneNumber('GB') == '+44 20 7946 0958'
    assert IsPhoneNumber('FR') == '+33 1 23 45 67 89'
    assert repr(IsPhoneNumber()) == "IsPhoneNumber(*)"
    assert repr(IsPhoneNumber('US')) == "IsPhoneNumber('US')"

    with pytest.raises(AssertionError):
        IsPhoneNumber('GB') == '555-123-4567'
    with pytest.raises(AssertionError):
        IsPhoneNumber('US') == '020 7946 0958'
    with pytest.raises(AssertionError):
        IsPhoneNumber() == 5551234567
    with pytest.raises(AssertionError):
        IsPhoneNumber() == None


def test_is_credit_card_public_contract():
    from dirty_equals import IsCreditCard

    assert IsCreditCard() == '4111111111111111'
    assert IsCreditCard() == 4111111111111111
    assert IsCreditCard() == '4111 1111 1111 1111'
    assert IsCreditCard('Visa') == '4111111111111111'
    assert IsCreditCard('Mastercard') == '5555555555554444'
    assert IsCreditCard('AmericanExpress') == '378282246310005'

    with pytest.raises(AssertionError):
        IsCreditCard() == '4111111111111112'
    with pytest.raises(AssertionError):
        IsCreditCard('Visa') == '5555555555554444'
    with pytest.raises(AssertionError):
        IsCreditCard('Mastercard') == '4111111111111111'
