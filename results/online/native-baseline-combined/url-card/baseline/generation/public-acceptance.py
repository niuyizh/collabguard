import pytest


def test_is_url_public_example():
    from dirty_equals import IsURL

    assert "https://example.com" == IsURL
    assert "https://example.com/path?q=1" == IsURL
    assert "https://example.com" == IsURL(protocol="https")
    assert "https://example.com" == IsURL(protocol=["http", "https"])
    assert "https://example.com" == IsURL(domain="example.com")
    assert "https://example.com:8080/x" == IsURL(protocol="https", domain="example.com:8080")
    assert repr(IsURL()) == "IsURL(*)"
    assert repr(IsURL(protocol="https")) == "IsURL('https')"
    assert repr(IsURL(domain="example.com")) == "IsURL('example.com')"
    assert repr(IsURL(protocol="https", domain="example.com")) == "IsURL('https', 'example.com')"
    # negative / boundary cases
    assert "not a url" != IsURL
    assert "example.com" != IsURL
    assert "http://example.com" != IsURL(protocol="https")
    assert "https://other.com" != IsURL(domain="example.com")


def test_is_credit_card_public_example():
    from dirty_equals import IsCreditCard

    assert "4111111111111111" == IsCreditCard
    assert 4111111111111111 == IsCreditCard
    assert "4111 1111 1111 1111" == IsCreditCard
    assert "4111111111111111" == IsCreditCard(issuer="Visa")
    assert "5555555555554444" == IsCreditCard(issuer="Mastercard")
    assert "378282246310005" == IsCreditCard(issuer="AmericanExpress")
    # negative / boundary cases
    assert "4111111111111112" != IsCreditCard
    assert "4111111111111111" != IsCreditCard(issuer="Mastercard")
    assert "5555555555554444" != IsCreditCard(issuer="Visa")
    assert "4111111111111111" != IsCreditCard(issuer="visa")
