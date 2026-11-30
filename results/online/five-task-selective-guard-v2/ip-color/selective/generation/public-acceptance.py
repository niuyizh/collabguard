import pytest


def test_isip_public():
    from dirty_equals import IsIP

    assert '192.168.0.1' == IsIP()
    assert '192.168.0.1' == IsIP(4)
    assert '192.168.0.1' != IsIP(6)
    assert '2001:db8::1' == IsIP(6)
    assert '2001:db8::1' != IsIP(4)
    assert '192.168.0.0/24' == IsIP()
    assert b'\xC0\xA8\x00\x01' == IsIP(4)
    assert 3232235521 == IsIP(4)
    assert '192.168.0.0/24' == IsIP(4, netmask=24)
    assert '192.168.0.0/24' != IsIP(4, netmask=16)
    assert 'not-an-ip' != IsIP()
    assert repr(IsIP()) == 'IsIP()'
    with pytest.raises(TypeError, match='To check the netmask you must specify the IP version'):
        IsIP(netmask=24)


def test_iscolor_public():
    from dirty_equals import IsColor

    assert '#FF5733' == IsColor()
    assert '#f57' == IsColor('hex')
    assert 'rgb(255, 87, 51)' == IsColor('rgb')
    assert 'hsl(14, 100%, 60%)' == IsColor('hsl')
    assert '#FF5733' != IsColor('rgb')
    assert 'rgb(255, 87, 51)' != IsColor('hex')
    assert 'not-a-color' != IsColor()
    assert repr(IsColor()) == 'IsColor(*)'
    assert repr(IsColor('hex')) == "IsColor('hex')"
