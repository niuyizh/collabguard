import pytest

from dirty_equals import IsCreditCard, IsURL


def test_isurl_public_examples():
    assert 'https://example.com' == IsURL
    assert 'https://example.com/path?q=1' == IsURL
    assert 'https://example.com' == IsURL('https')
    assert 'https://example.com' == IsURL(['https', 'http'])
    assert 'http://example.com' != IsURL('https')
    assert 'https://example.com:8080/x' == IsURL('https', 'example.com:8080')
    assert 'https://example.com:8080/x' != IsURL('https', 'example.com')
    assert 'not a url' != IsURL
    assert repr(IsURL) == 'IsURL(*)'
    assert repr(IsURL('https')) == "IsURL('https')"
    assert repr(IsURL('https', 'example.com')) == "IsURL('https', 'example.com')"


def test_iscreditcard_public_examples():
    assert '4111111111111111' == IsCreditCard
    assert 4111111111111111 == IsCreditCard
    assert '4111 1111 1111 1111' == IsCreditCard
    assert '4111111111111111' == IsCreditCard('Visa')
    assert '5555555555554444' == IsCreditCard('Mastercard')
    assert '378282246310005' == IsCreditCard('AmericanExpress')
    assert '4111111111111111' != IsCreditCard('Mastercard')
    assert '4111111111111112' != IsCreditCard
    assert 'not a card' != IsCreditCard
    assert repr(IsCreditCard) == 'IsCreditCard(*)'
    assert repr(IsCreditCard('Visa')) == "IsCreditCard('Visa')"
