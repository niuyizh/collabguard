import pytest

from dirty_equals import IsURL, IsCreditCard


def test_isurl_protocol_and_domain():
    assert 'https://example.com/path' == IsURL()
    assert 'https://example.com' == IsURL(protocol='https')
    assert 'https://example.com' == IsURL(protocol=['http', 'https'])
    assert 'https://example.com' == IsURL(domain='example.com')
    assert 'https://example.com:8000/x' == IsURL(domain='example.com:8000')
    assert 'https://example.com' == IsURL('https', 'example.com')
    assert repr(IsURL()) == 'IsURL(*)'
    assert repr(IsURL('https')) == "IsURL('https')"
    assert repr(IsURL('example.com')) == "IsURL('example.com')"
    assert repr(IsURL('https', 'example.com')) == "IsURL('https', 'example.com')"
    # negative / boundary cases
    assert 'not a url' != IsURL()
    assert 'http://example.com' != IsURL(protocol='https')
    assert 'https://other.com' != IsURL(domain='example.com')


def test_iscreditcard_luhn_and_issuer():
    assert '4111111111111111' == IsCreditCard()
    assert 4111111111111111 == IsCreditCard()
    assert '4111 1111 1111 1111' == IsCreditCard()
    assert '4111111111111111' == IsCreditCard(issuer='Visa')
    assert '5555555555554444' == IsCreditCard(issuer='Mastercard')
    assert '378282246310005' == IsCreditCard(issuer='AmericanExpress')
    # negative / boundary cases
    assert '4111111111111112' != IsCreditCard()
    assert '5555555555554444' != IsCreditCard(issuer='Visa')
    assert '4111111111111111' != IsCreditCard(issuer='visa')
