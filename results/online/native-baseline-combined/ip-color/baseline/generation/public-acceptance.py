import pytest
from dirty_equals import IsIP, IsColor


def test_isip_public():
    assert '192.168.0.1' == IsIP()
    assert '::1' == IsIP()
    assert '192.168.0.1' == IsIP(version=4)
    assert '::1' == IsIP(version=6)
    assert '192.168.0.1' != IsIP(version=6)
    assert '192.168.0.0/24' == IsIP(version=4, netmask=24)
    assert b'\xC0\xA8\x00\x01' == IsIP()
    assert repr(IsIP()) == 'IsIP()'
    with pytest.raises(TypeError, match='To check the netmask you must specify the IP version'):
        IsIP(netmask=24)


def test_iscolor_public():
    assert '#FF5733' == IsColor()
    assert '#f57' == IsColor('hex')
    assert 'rgb(255, 87, 51)' == IsColor('rgb')
    assert 'hsl(14, 100%, 60%)' == IsColor('hsl')
    assert '#FF5733' != IsColor('rgb')
    assert repr(IsColor()) == 'IsColor(*)'
    assert repr(IsColor('hex')) == "IsColor('hex')"
