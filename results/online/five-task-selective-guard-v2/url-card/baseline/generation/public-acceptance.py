"""Public acceptance checks for Feature A (IsURL) and Feature B (IsCreditCard)."""


def test_isurl_public_contract():
    from dirty_equals import IsURL

    # basic structure validation
    assert 'https://example.com' == IsURL
    assert 'http://example.com/path?q=1' == IsURL
    assert 'not a url' != IsURL
    assert 'example.com' != IsURL

    # protocol filtering, single value and list
    assert 'https://example.com' == IsURL(protocol='https')
    assert 'http://example.com' != IsURL(protocol='https')
    assert 'ftp://example.com' == IsURL(protocol=['ftp', 'sftp'])
    assert 'https://example.com' != IsURL(protocol=['ftp', 'sftp'])

    # domain matching against full netloc (including port)
    assert 'https://example.com' == IsURL(domain='example.com')
    assert 'https://example.com:8080' == IsURL(domain='example.com:8080')
    assert 'https://other.com' != IsURL(domain='example.com')

    # both parameters
    assert 'https://example.com' == IsURL('https', 'example.com')
    assert 'http://example.com' != IsURL('https', 'example.com')

    # representation format
    assert repr(IsURL) == 'IsURL(*)'
    assert repr(IsURL('https')) == "IsURL('https')"
    assert repr(IsURL('example.com')) == "IsURL('example.com')"
    assert repr(IsURL('https', 'example.com')) == "IsURL('https', 'example.com')"


def test_iscreditcard_public_contract():
    from dirty_equals import IsCreditCard

    # Luhn-valid numbers, string and int input
    assert '4111111111111111' == IsCreditCard
    assert 4111111111111111 == IsCreditCard
    assert '4111 1111 1111 1111' == IsCreditCard
    assert '4111111111111112' != IsCreditCard
    assert '1234567890123456' != IsCreditCard

    # issuer-specific validation, case-sensitive exact names
    assert '4111111111111111' == IsCreditCard('Visa')
    assert '5555555555554444' == IsCreditCard('Mastercard')
    assert '378282246310005' == IsCreditCard('AmericanExpress')
    assert '5555555555554444' != IsCreditCard('Visa')
    assert '4111111111111111' != IsCreditCard('AmericanExpress')
    assert '4111111111111111' != IsCreditCard('visa')
