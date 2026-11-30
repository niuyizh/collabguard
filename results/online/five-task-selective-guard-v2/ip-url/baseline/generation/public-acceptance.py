import pytest


def test_isip_public():
    from dirty_equals import IsIP

    assert "192.168.0.1" == IsIP()
    assert "::1" == IsIP()
    assert "192.168.0.1" == IsIP(4)
    assert "::1" == IsIP(6)
    assert "192.168.0.1/24" == IsIP(4)
    assert b'\xC0\xA8\x00\x01' == IsIP(4)
    assert "192.168.0.1" == IsIP(4, netmask="255.255.255.0")
    assert "192.168.0.1" == IsIP(4, netmask=24)
    assert repr(IsIP()) == "IsIP()"
    with pytest.raises(TypeError, match="To check the netmask you must specify the IP version"):
        IsIP(netmask=24)
    assert "::1" != IsIP(4)
    assert "not-an-ip" != IsIP()


def test_isurl_public():
    from dirty_equals import IsURL

    assert "https://example.com" == IsURL()
    assert "https://example.com/path?q=1" == IsURL()
    assert "https://example.com" == IsURL("https")
    assert "https://example.com" == IsURL(protocol="https")
    assert "https://example.com" == IsURL("https", "example.com")
    assert "https://example.com:8080/x" == IsURL(domain="example.com:8080")
    assert "http://example.com" != IsURL("https")
    assert "https://example.com" != IsURL(domain="other.com")
    assert "not a url" != IsURL()
    assert repr(IsURL()) == "IsURL(*)"
    assert repr(IsURL("https")) == "IsURL('https')"
    assert repr(IsURL("example.com")) == "IsURL('example.com')"
    assert repr(IsURL("https", "example.com")) == "IsURL('https', 'example.com')"
