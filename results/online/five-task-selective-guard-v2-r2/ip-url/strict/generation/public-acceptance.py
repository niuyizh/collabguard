import pytest


def test_isip_public():
    from dirty_equals import IsIP

    assert '127.0.0.1' == IsIP()
    assert '::1' == IsIP()
    assert '127.0.0.1' == IsIP(4)
    assert '::1' == IsIP(6)
    assert '127.0.0.1' != IsIP(6)
    assert '::1' != IsIP(4)
    assert '192.168.0.0/24' == IsIP()
    assert '192.168.0.0/24' == IsIP(4, netmask=24)
    assert '192.168.0.0/24' == IsIP(4, netmask='255.255.255.0')
    assert '192.168.0.0/24' != IsIP(4, netmask=16)
    assert b'\xC0\xA8\x00\x01' == IsIP(4)
    assert 'not-an-ip' != IsIP()
    assert repr(IsIP()) == 'IsIP()'
    with pytest.raises(TypeError, match='To check the netmask you must specify the IP version'):
        IsIP(netmask=24)


def test_isurl_public():
    from dirty_equals import IsURL

    assert 'http://example.com' == IsURL()
    assert 'https://example.com/path?q=1' == IsURL()
    assert 'not a url' != IsURL()
    assert 'http://example.com' == IsURL('http')
    assert 'https://example.com' != IsURL('http')
    assert 'https://example.com' == IsURL(['http', 'https'])
    assert 'http://example.com' == IsURL(domain='example.com')
    assert 'http://other.com' != IsURL(domain='example.com')
    assert 'http://example.com:8000' == IsURL(domain='example.com:8000')
    assert repr(IsURL()) == 'IsURL(*)'
    assert repr(IsURL('http')) == "IsURL('http')"
    assert repr(IsURL(domain='example.com')) == "IsURL('example.com')"
    assert repr(IsURL('http', 'example.com')) == "IsURL('http', 'example.com')"
