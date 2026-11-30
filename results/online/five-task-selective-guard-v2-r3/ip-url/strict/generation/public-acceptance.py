import ipaddress

import pytest


def test_isip_public_behavior():
    from dirty_equals import IsIP

    assert repr(IsIP()) == 'IsIP()'
    assert '192.168.0.1' == IsIP()
    assert '192.168.0.1' == IsIP(4)
    assert '192.168.0.1' != IsIP(6)
    assert '2001:db8::1' == IsIP(6)
    assert '2001:db8::1' != IsIP(4)
    assert '192.168.0.0/24' == IsIP()
    assert b'\xC0\xA8\x00\x01' == IsIP(4)
    assert ipaddress.ip_address('192.168.0.1') == IsIP(4)
    assert 'not-an-ip' != IsIP()
    assert '192.168.0.1' == IsIP(4, netmask='255.255.255.0')
    assert '192.168.0.1' != IsIP(4, netmask='255.255.0.0')
    with pytest.raises(TypeError, match='To check the netmask you must specify the IP version'):
        IsIP(netmask='255.255.255.0')


def test_isurl_public_behavior():
    from dirty_equals import IsURL

    assert repr(IsURL()) == 'IsURL(*)'
    assert repr(IsURL('https')) == "IsURL('https')"
    assert repr(IsURL(domain='example.com')) == "IsURL('example.com')"
    assert repr(IsURL('https', 'example.com')) == "IsURL('https', 'example.com')"

    assert 'https://example.com/path' == IsURL()
    assert 'https://example.com' == IsURL(protocol='https')
    assert 'https://example.com' != IsURL(protocol='http')
    assert 'https://example.com' == IsURL(protocol=['http', 'https'])
    assert 'https://example.com:8080/x' == IsURL(domain='example.com:8080')
    assert 'https://example.com' != IsURL(domain='other.com')
    assert 'not a url' != IsURL()
