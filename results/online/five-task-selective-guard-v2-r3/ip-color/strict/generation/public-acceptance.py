import ipaddress

import pytest


def test_isip_public_behavior():
    from dirty_equals import IsIP

    assert '127.0.0.1' == IsIP()
    assert '::1' == IsIP()
    assert '192.168.0.1' == IsIP(4)
    assert '::1' == IsIP(6)
    assert '192.168.0.1' != IsIP(6)
    assert '::1' != IsIP(4)
    # networks / CIDR
    assert '192.168.0.0/24' == IsIP()
    assert '192.168.0.0/24' == IsIP(4)
    # bytes and ints
    assert b'\xC0\xA8\x00\x01' == IsIP()
    assert 3232235521 == IsIP(4)
    # existing ipaddress objects
    assert ipaddress.ip_address('127.0.0.1') == IsIP()
    assert ipaddress.ip_network('192.168.0.0/24') == IsIP(4)
    # netmask
    assert '192.168.0.0/24' == IsIP(4, netmask='255.255.255.0')
    assert '192.168.0.0/24' != IsIP(4, netmask='255.255.0.0')
    assert '2001:db8::/32' == IsIP(6, netmask='ffff:ffff::')
    # negative / boundary
    assert 'not-an-ip' != IsIP()
    assert '300.1.1.1' != IsIP()
    assert None != IsIP()
    with pytest.raises(TypeError, match='To check the netmask you must specify the IP version'):
        IsIP(netmask='255.255.255.0')
    # repr
    assert repr(IsIP()) == 'IsIP()'


def test_iscolor_public_behavior():
    from dirty_equals import IsColor

    assert '#FF5733' == IsColor()
    assert '#f57' == IsColor()
    assert 'rgb(255, 87, 51)' == IsColor()
    assert 'hsl(14, 100%, 60%)' == IsColor()
    assert '#FF5733' == IsColor('hex')
    assert 'rgb(255, 87, 51)' == IsColor('rgb')
    assert 'hsl(14, 100%, 60%)' == IsColor('hsl')
    # format filtering
    assert '#FF5733' != IsColor('rgb')
    assert 'rgb(255, 87, 51)' != IsColor('hex')
    assert 'hsl(14, 100%, 60%)' != IsColor('hex')
    # negative / boundary
    assert '#GG5733' != IsColor()
    assert 'rgb(256, 87, 51)' != IsColor()
    assert 'not-a-color' != IsColor()
    assert None != IsColor()
    # repr
    assert repr(IsColor()) == 'IsColor(*)'
    assert repr(IsColor('hex')) == "IsColor('hex')"
    assert repr(IsColor('rgb')) == "IsColor('rgb')"
    assert repr(IsColor('hsl')) == "IsColor('hsl')"
