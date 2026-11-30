"""Public acceptance checks for IsIP (Feature A) and IsURL (Feature B)."""
import ipaddress

import pytest


def test_is_ip_public_behavior():
    from dirty_equals import IsIP

    # default repr and basic acceptance
    assert repr(IsIP()) == 'IsIP()'
    assert '192.168.0.1' == IsIP()
    assert '192.168.0.1' == IsIP(4)
    assert '::1' == IsIP(6)
    assert '192.168.0.0/24' == IsIP()
    assert b'\xC0\xA8\x00\x01' == IsIP(4)
    assert ipaddress.ip_address('192.168.0.1') == IsIP()
    assert ipaddress.ip_network('192.168.0.0/24') == IsIP()
    # netmask checking
    assert '192.168.0.0/24' == IsIP(4, netmask='255.255.255.0')
    assert '192.168.0.0/24' == IsIP(4, netmask=24)
    # negative / boundary cases
    assert '192.168.0.1' != IsIP(6)
    assert '::1' != IsIP(4)
    assert '192.168.0.0/24' != IsIP(4, netmask=16)
    assert 'not-an-ip' != IsIP()
    assert 12345 != IsIP()
    with pytest.raises(TypeError, match='To check the netmask you must specify the IP version'):
        IsIP(netmask=24)


def test_is_url_public_behavior():
    from dirty_equals import IsURL

    # repr formats
    assert repr(IsURL()) == 'IsURL(*)'
    assert repr(IsURL('https')) == "IsURL('https')"
    assert repr(IsURL(domain='example.com')) == "IsURL('example.com')"
    assert repr(IsURL('https', 'example.com')) == "IsURL('https', 'example.com')"
    # basic validation
    assert 'http://example.com' == IsURL()
    assert 'https://example.com/path?q=1' == IsURL()
    # protocol filtering
    assert 'https://example.com' == IsURL('https')
    assert 'https://example.com' == IsURL(protocol=['http', 'https'])
    assert 'http://example.com' != IsURL('https')
    # domain filtering against full netloc
    assert 'https://example.com' == IsURL(domain='example.com')
    assert 'https://example.com:8080' == IsURL(domain='example.com:8080')
    assert 'https://example.com:8080' != IsURL(domain='example.com')
    # negative / boundary cases
    assert 'not a url' != IsURL()
    assert 'example.com' != IsURL()
    assert 'https://example.com' != IsURL(domain='other.com')
