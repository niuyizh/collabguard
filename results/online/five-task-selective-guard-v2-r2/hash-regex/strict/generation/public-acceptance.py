import re

import pytest


def test_is_hash_public():
    from dirty_equals import IsHash

    md5 = 'd41d8cd98f00b204e9800998ecf8427e'
    sha1 = 'da39a3ee5e6b4b0d3255bfef95601890afd80709'
    sha256 = 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'
    sha512 = (
        'cf83e1357eefb8bdf1542850d66d8007d620e4050b5715dc83f4a921d36ce9ce'
        '47d0d13c5d85f2b0ff8318d2877eec2f63b931bd47417a81a538327af927da3e'
    )

    assert md5 == IsHash('md5')
    assert sha1 == IsHash('sha1')
    assert sha256 == IsHash('sha256')
    assert sha512 == IsHash('sha512')
    assert sha256.upper() == IsHash('sha256')

    # wrong length for the algorithm
    assert md5 != IsHash('sha256')
    assert sha1 != IsHash('md5')
    # non-hex characters
    assert ('z' * 32) != IsHash('md5')
    # non-string values
    assert 123 != IsHash('md5')
    assert None != IsHash('md5')

    # repr preserves the case of the algorithm as provided
    assert repr(IsHash('md5')) == "IsHash('md5')"
    assert repr(IsHash('SHA256')) == "IsHash('SHA256')"


def test_is_regex_public():
    from dirty_equals import IsRegex

    assert 'abc123' == IsRegex(r'^[a-z]+\d+$')
    assert 'abc' != IsRegex(r'^[a-z]+\d+$')
    assert 'ABC' != IsRegex(r'^[a-z]+$')
    assert 'ABC' == IsRegex(r'^[a-z]+$', re.IGNORECASE)
    assert 123 != IsRegex(r'^\d+$')

    assert repr(IsRegex(r'^\d+$')) == "IsRegex('^\\\\d+$')"
    assert repr(IsRegex(r'^[a-z]+$', re.IGNORECASE)) == "IsRegex('^[a-z]+$', re.IGNORECASE)"
