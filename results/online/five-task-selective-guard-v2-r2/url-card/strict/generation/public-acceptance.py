import pytest


def test_is_url_public():
    from dirty_equals import IsURL

    assert 'https://example.com' == IsURL
    assert 'https://example.com/path?q=1' == IsURL
    assert 'https://example.com' == IsURL('https')
    assert 'https://example.com' == IsURL(['http', 'https'])
    assert 'https://example.com' == IsURL(protocol='https')
    assert 'https://example.com' == IsURL(domain='example.com')
    assert 'https://example.com:8080/x' == IsURL('https', 'example.com:8080')
    # negatives / boundaries
    assert 'https://example.com' != IsURL('http')
    assert 'https://example.com' != IsURL(['ftp'])
    assert 'https://example.com' != IsURL(domain='other.com')
    assert 'not a url' != IsURL
    assert 'example.com' != IsURL
    assert 123 != IsURL
    assert repr(IsURL) == 'IsURL(*)'
    assert repr(IsURL('https')) == "IsURL('https')"
    assert repr(IsURL(domain='example.com')) == "IsURL('example.com')"
    assert repr(IsURL('https', 'example.com')) == "IsURL('https', 'example.com')"


def test_is_credit_card_public():
    from dirty_equals import IsCreditCard

    assert '4111111111111111' == IsCreditCard
    assert '4111111111111111' == IsCreditCard('Visa')
    assert '5555555555554444' == IsCreditCard('Mastercard')
    assert '378282246310005' == IsCreditCard('AmericanExpress')
    # negatives / boundaries
    assert '4111111111111112' != IsCreditCard
    assert '4111111111111111' != IsCreditCard('Mastercard')
    assert '5555555555554444' != IsCreditCard('Visa')
    assert 'not a card' != IsCreditCard
    assert '4111111111111111' != IsCreditCard('visa')
