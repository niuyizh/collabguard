import pytest


def test_is_ip_public_behavior():
    from dirty_equals import IsIP

    assert repr(IsIP()) == 'IsIP()'
    assert '192.168.0.1' == IsIP()
    assert '192.168.0.1' == IsIP(4)
    assert '192.168.0.1' != IsIP(6)
    assert '2001:db8::1' == IsIP(6)
    assert '2001:db8::1' != IsIP(4)
    assert '192.168.0.0/24' == IsIP()
    assert '192.168.0.1' == IsIP(4, netmask='255.255.255.0')
    assert '192.168.0.1' != IsIP(4, netmask='255.255.0.0')
    assert b'\xC0\xA8\x00\x01' == IsIP(4)
    assert 'not-an-ip' != IsIP()
    with pytest.raises(TypeError, match='To check the netmask you must specify the IP version'):
        IsIP(netmask='255.255.255.0')


def test_is_color_public_behavior():
    from dirty_equals import IsColor

    assert repr(IsColor()) == 'IsColor(*)'
    assert repr(IsColor('hex')) == "IsColor('hex')"
    assert '#FF5733' == IsColor()
    assert '#f57' == IsColor('hex')
    assert 'rgb(255, 87, 51)' == IsColor('rgb')
    assert 'hsl(14, 100%, 60%)' == IsColor('hsl')
    assert '#FF5733' != IsColor('rgb')
    assert 'rgb(255, 87, 51)' != IsColor('hex')
    assert 'not-a-color' != IsColor()
