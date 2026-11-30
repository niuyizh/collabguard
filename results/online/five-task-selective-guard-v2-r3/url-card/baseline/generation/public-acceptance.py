"""Public acceptance checks for Feature A (IsURL) and Feature B (IsCreditCard).

Kept outside the repository on purpose.
"""


def test_isurl_public_contract():
    from dirty_equals import IsURL

    # basic structure validation
    assert 'http://example.com' == IsURL
    assert 'https://example.com/path?q=1' == IsURL
    assert 'not a url' != IsURL
    assert 'example.com' != IsURL

    # protocol filtering, single value and list
    assert 'https://example.com' == IsURL(protocol='https')
    assert 'http://example.com' != IsURL(protocol='https')
    assert 'http://example.com' == IsURL(protocol=['http', 'https'])
    assert 'ftp://example.com' != IsURL(protocol=['http', 'https'])

    # domain matching against full netloc (including port)
    assert 'https://example.com' == IsURL(domain='example.com')
    assert 'https://other.com' != IsURL(domain='example.com')
    assert 'https://example.com:8000' == IsURL(domain='example.com:8000')
    assert 'https://example.com:8000' != IsURL(domain='example.com')

    # both parameters
    assert 'https://example.com' == IsURL('https', 'example.com')
    assert 'http://example.com' != IsURL('https', 'example.com')

    # representation format
    assert repr(IsURL) == 'IsURL(*)'
    assert repr(IsURL(protocol='https')) == "IsURL('https')"
    assert repr(IsURL(domain='example.com')) == "IsURL('example.com')"
    assert repr(IsURL('https', 'example.com')) == "IsURL('https', 'example.com')"


def test_iscreditcard_public_contract():
    from dirty_equals import IsCreditCard

    # Luhn-valid numbers
    assert '4242424242424242' == IsCreditCard
    assert '4111111111111111' == IsCreditCard
    assert 4242424242424242 == IsCreditCard
    assert '4242 4242 4242 4242' == IsCreditCard
    assert '4242-4242-4242-4242' == IsCreditCard

    # Luhn-invalid / non-numeric
    assert '4242424242424241' != IsCreditCard
    assert 'abcdefghijklmnop' != IsCreditCard
    assert '' != IsCreditCard

    # issuer detection, case-sensitive exact names
    assert '4242424242424242' == IsCreditCard(issuer='Visa')
    assert '5555555555554444' == IsCreditCard(issuer='Mastercard')
    assert '378282246310005' == IsCreditCard(issuer='AmericanExpress')
    assert '4242424242424242' != IsCreditCard(issuer='Mastercard')
    assert '5555555555554444' != IsCreditCard(issuer='Visa')
    assert '4242424242424242' != IsCreditCard(issuer='visa')
