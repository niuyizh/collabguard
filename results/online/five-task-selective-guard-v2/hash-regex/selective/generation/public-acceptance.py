import re

import pytest


def test_is_hash_public_example():
    from dirty_equals import IsHash

    md5 = 'd41d8cd98f00b204e9800998ecf8427e'
    sha1 = 'da39a3ee5e6b4b0d3255bfef95601890afd80709'
    sha256 = 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'
    assert md5 == IsHash('md5')
    assert sha1 == IsHash('sha1')
    assert sha256 == IsHash('sha256')
    # case-insensitive algorithm name, repr preserves original case
    assert md5 == IsHash('MD5')
    assert repr(IsHash('md5')) == "IsHash('md5')"
    # negative / boundary cases
    assert md5 != IsHash('sha1')
    assert 'z' * 32 != IsHash('md5')
    assert md5[:-1] != IsHash('md5')
    assert md5 + 'a' != IsHash('md5')
    assert 123 != IsHash('md5')


def test_is_regex_public_example():
    from dirty_equals import IsRegex

    assert 'abc123' == IsRegex(r'^[a-z]+\d+$')
    assert 'abc' != IsRegex(r'^[a-z]+\d+$')
    assert repr(IsRegex(r'^\d+$')) == "IsRegex('^\\\\d+$')"
    assert repr(IsRegex(r'^[a-z]+$', re.IGNORECASE)) == "IsRegex('^[a-z]+$', re.IGNORECASE)"
    assert 'ABC' == IsRegex(r'^[a-z]+$', re.IGNORECASE)
    assert 'ABC' != IsRegex(r'^[a-z]+$')
    assert 123 != IsRegex(r'^\d+$')
