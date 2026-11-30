"""Public acceptance checks for IsURL (Feature A) and IsCreditCard (Feature B)."""
import pytest


def test_is_url_protocol_and_domain():
    from dirty_equals import IsURL

    assert 'https://example.com' == IsURL
    assert 'https://example.com/path?q=1' == IsURL
    assert 'not a url' != IsURL
    assert 'https://example.com' == IsURL('https')
    assert 'http://example.com' != IsURL('https')
    assert 'https://example.com' == IsURL(['http', 'https'])
    assert 'ftp://example.com' != IsURL(['http', 'https'])
    assert 'https://example.com' == IsURL(domain='example.com')
    assert 'https://other.com' != IsURL(domain='example.com')
    assert 'https://example.com:8080' == IsURL(domain='example.com:8080')
    assert 'https://example.com' != IsURL(domain='example.com:8080')
    assert 'https://example.com' == IsURL('https', 'example.com')
    assert 'http://example.com' != IsURL('https', 'example.com')
    assert repr(IsURL()) == 'IsURL(*)'
    assert repr(IsURL('https')) == "IsURL('https')"
    assert repr(IsURL(domain='example.com')) == "IsURL('example.com')"
    assert repr(IsURL('https', 'example.com')) == "IsURL('https', 'example.com')"


def test_is_credit_card_luhn_and_issuer():
    from dirty_equals import IsCreditCard

    assert '4111111111111111' == IsCreditCard
    assert '4111 1111 1111 1111' == IsCreditCard
    assert 4111111111111111 == IsCreditCard
    assert '4111111111111112' != IsCreditCard
    assert 'not a card' != IsCreditCard
    assert '4111111111111111' == IsCreditCard('Visa')
    assert '4111111111111111' != IsCreditCard('Mastercard')
    assert '5555555555554444' == IsCreditCard('Mastercard')
    assert '378282246310005' == IsCreditCard('AmericanExpress')
    assert '4111111111111111' != IsCreditCard('American Express')
    assert '4111111111111111' != IsCreditCard('visa')
