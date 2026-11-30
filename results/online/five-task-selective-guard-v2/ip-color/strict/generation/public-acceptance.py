"""Public acceptance checks for Feature A (IsIP) and Feature B (IsColor)."""
import ipaddress


def test_isip_public_contract():
    from dirty_equals import IsIP

    # default repr
    assert repr(IsIP()) == 'IsIP()'
    # basic addresses and networks
    assert '192.168.0.1' == IsIP()
    assert '2001:db8::1' == IsIP()
    assert '192.168.0.0/24' == IsIP()
    # version filtering
    assert '192.168.0.1' == IsIP(4)
    assert '192.168.0.1' != IsIP(6)
    assert '2001:db8::1' == IsIP(6)
    assert '2001:db8::1' != IsIP(4)
    # bytes input
    assert b'\xC0\xA8\x00\x01' == IsIP(4)
    # integer input
    assert 3232235521 == IsIP(4)
    # existing ipaddress objects
    assert ipaddress.ip_address('192.168.0.1') == IsIP(4)
    assert ipaddress.ip_network('192.168.0.0/24') == IsIP(4)
    # netmask
    assert '192.168.0.0/24' == IsIP(4, netmask='255.255.255.0')
    assert '192.168.0.0/24' != IsIP(4, netmask='255.255.0.0')
    # netmask without version -> TypeError with exact message
    try:
        IsIP(netmask='255.255.255.0')
    except TypeError as e:
        assert str(e) == 'To check the netmask you must specify the IP version'
    else:
        raise AssertionError('expected TypeError')
    # negative cases
    assert 'not-an-ip' != IsIP()
    assert '192.168.0.1' != IsIP(4, netmask='255.255.255.0')


def test_iscolor_public_contract():
    from dirty_equals import IsColor

    # repr conventions
    assert repr(IsColor()) == 'IsColor(*)'
    assert repr(IsColor('hex')) == "IsColor('hex')"
    assert repr(IsColor('rgb')) == "IsColor('rgb')"
    assert repr(IsColor('hsl')) == "IsColor('hsl')"
    # hex
    assert '#FF5733' == IsColor('hex')
    assert '#f57' == IsColor('hex')
    assert '#FF5733' == IsColor()
    # rgb
    assert 'rgb(255, 87, 51)' == IsColor('rgb')
    assert 'rgb(255, 87, 51)' == IsColor()
    # hsl
    assert 'hsl(14, 100%, 60%)' == IsColor('hsl')
    assert 'hsl(14, 100%, 60%)' == IsColor()
    # format filtering (negative)
    assert '#FF5733' != IsColor('rgb')
    assert 'rgb(255, 87, 51)' != IsColor('hex')
    assert 'hsl(14, 100%, 60%)' != IsColor('hex')
    # invalid colors
    assert 'not-a-color' != IsColor()
    assert '#GGGGGG' != IsColor()
