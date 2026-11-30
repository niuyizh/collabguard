import pytest


def test_isip_public_examples():
    from dirty_equals import IsIP

    assert "192.168.0.1" == IsIP()
    assert "::1" == IsIP()
    assert "192.168.0.1" == IsIP(version=4)
    assert "::1" == IsIP(version=6)
    assert "192.168.0.1/24" == IsIP(version=4, netmask=24)
    assert b"\xC0\xA8\x00\x01" == IsIP(version=4)
    assert repr(IsIP()) == "IsIP()"
    with pytest.raises(TypeError, match="To check the netmask you must specify the IP version"):
        IsIP(netmask=24)
    with pytest.raises(ValueError):
        "::1" == IsIP(version=4)
    with pytest.raises(ValueError):
        "not-an-ip" == IsIP()


def test_isurl_public_examples():
    from dirty_equals import IsURL

    assert "https://example.com/path" == IsURL()
    assert "https://example.com" == IsURL(protocol="https")
    assert "https://example.com" == IsURL(protocol=["http", "https"])
    assert "https://example.com:8080/x" == IsURL(domain="example.com:8080")
    assert repr(IsURL()) == "IsURL(*)"
    assert repr(IsURL(protocol="https")) == "IsURL('https')"
    assert repr(IsURL(domain="example.com")) == "IsURL('example.com')"
    assert repr(IsURL(protocol="https", domain="example.com")) == "IsURL('https', 'example.com')"
    with pytest.raises(ValueError):
        "http://example.com" == IsURL(protocol="https")
    with pytest.raises(ValueError):
        "not a url" == IsURL()
