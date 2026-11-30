import ipaddress

import pytest

from dirty_equals import IsIP, IsURL


def test_isip_public_behavior():
    assert '192.168.0.1' == IsIP
    assert '192.168.0.1' == IsIP(4)
    assert '192.168.0.1' != IsIP(6)
    assert '2001:db8::1' == IsIP(6)
    assert '2001:db8::1' != IsIP(4)
    assert '192.168.0.0/24' == IsIP
    assert '192.168.0.0/24' == IsIP(4, netmask=24)
    assert '192.168.0.0/24' != IsIP(4, netmask=16)
    assert b'\xC0\xA8\x00\x01' == IsIP(4)
    assert ipaddress.ip_address('192.168.0.1') == IsIP(4)
    assert 'not-an-ip' != IsIP
    assert repr(IsIP()) == 'IsIP()'
    with pytest.raises(TypeError, match='To check the netmask you must specify the IP version'):
        IsIP(netmask=24)


def test_isurl_public_behavior():
    assert 'https://example.com/path' == IsURL
    assert 'https://example.com' == IsURL('https')
    assert 'https://example.com' == IsURL(['https', 'http'])
    assert 'http://example.com' == IsURL('https')
    assert 'https://example.com' == IsURL(domain='example.com')
    assert 'https://example.com:8080' == IsURL(domain='example.com:8080')
    assert 'https://example.com:8080' != IsURL(domain='example.com')
    assert 'not a url' != IsURL
    assert repr(IsURL()) == 'IsURL(*)'
    assert repr(IsURL('https')) == "IsURL('https')"
    assert repr(IsURL(domain='example.com')) == "IsURL('example.com')"
    assert repr(IsURL('https', 'example.com')) == "IsURL('https', 'example.com')"
