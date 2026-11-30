import pytest


def test_is_url_public():
    from dirty_equals import IsURL

    assert 'http://example.com' == IsURL
    assert 'https://example.com/path?q=1' == IsURL
    assert 'not a url' != IsURL
    assert 'example.com' != IsURL

    assert 'https://example.com' == IsURL('https')
    assert 'http://example.com' != IsURL('https')
    assert 'http://example.com' == IsURL(['http', 'https'])
    assert 'ftp://example.com' != IsURL(['http', 'https'])

    assert 'https://example.com' == IsURL(domain='example.com')
    assert 'https://other.com' != IsURL(domain='example.com')
    assert 'https://example.com:8080' == IsURL(domain='example.com:8080')
    assert 'https://example.com:8080' != IsURL(domain='example.com')

    assert 'https://example.com' == IsURL('https', 'example.com')
    assert 'http://example.com' != IsURL('https', 'example.com')

    assert repr(IsURL) == 'IsURL(*)'
    assert repr(IsURL('https')) == "IsURL('https')"
    assert repr(IsURL(domain='example.com')) == "IsURL('example.com')"
    assert repr(IsURL('https', 'example.com')) == "IsURL('https', 'example.com')"


def test_is_credit_card_public():
    from dirty_equals import IsCreditCard

    assert '4242424242424242' == IsCreditCard
    assert 4242424242424242 == IsCreditCard
    assert '4242 4242 4242 4242' == IsCreditCard
    assert '4242424242424241' != IsCreditCard
    assert 'not a card' != IsCreditCard

    assert '4242424242424242' == IsCreditCard('Visa')
    assert '5555555555554444' == IsCreditCard('Mastercard')
    assert '378282246310005' == IsCreditCard('AmericanExpress')
    assert '4242424242424242' != IsCreditCard('Mastercard')
    assert '5555555555554444' != IsCreditCard('Visa')
    assert '4242424242424242' != IsCreditCard('visa')
    assert '4242424242424242' != IsCreditCard('American Express')

    assert repr(IsCreditCard) == 'IsCreditCard(*)'
    assert repr(IsCreditCard('Visa')) == "IsCreditCard('Visa')"
