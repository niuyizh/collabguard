import pytest


def test_is_url_public():
    from dirty_equals import IsURL

    assert 'https://example.com' == IsURL
    assert 'https://example.com/path?q=1' == IsURL
    assert 'https://example.com' == IsURL('https')
    assert 'https://example.com' == IsURL(['http', 'https'])
    assert 'https://example.com' == IsURL(protocol='https')
    assert 'https://example.com' == IsURL(domain='example.com')
    assert 'https://example.com:8000' == IsURL('https', 'example.com:8000')
    # negative / boundary cases
    assert 'not a url' != IsURL
    assert 'http://example.com' != IsURL('https')
    assert 'https://example.com' != IsURL(domain='other.com')
    assert 'https://example.com:8000' != IsURL(domain='example.com')
    # repr formats
    assert str(IsURL) == 'IsURL(*)'
    assert str(IsURL('https')) == "IsURL('https')"
    assert str(IsURL(domain='example.com')) == "IsURL('example.com')"
    assert str(IsURL('https', 'example.com')) == "IsURL('https', 'example.com')"


def test_is_credit_card_public():
    from dirty_equals import IsCreditCard

    assert '4111111111111111' == IsCreditCard
    assert 4111111111111111 == IsCreditCard
    assert '4111 1111 1111 1111' == IsCreditCard
    assert '4111111111111111' == IsCreditCard('Visa')
    assert '5555555555554444' == IsCreditCard('Mastercard')
    assert '378282246310005' == IsCreditCard('AmericanExpress')
    # negative / boundary cases
    assert '4111111111111112' != IsCreditCard
    assert '4111111111111111' != IsCreditCard('Mastercard')
    assert '5555555555554444' != IsCreditCard('Visa')
    assert 'not a card' != IsCreditCard
    assert '4111111111111111' != IsCreditCard('visa')
