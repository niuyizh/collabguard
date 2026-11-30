import re

import pytest


def test_is_hash_public_example():
    from dirty_equals import IsHash

    # explicit examples from the public requirement
    assert 'd41d8cd98f00b204e9800998ecf8427e' == IsHash('md5')
    assert 'da39a3ee5e6b4b0d3255bfef95601890afd80709' == IsHash('sha1')
    assert 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855' == IsHash('sha256')
    # repr preserves the original case of the algorithm name
    assert repr(IsHash('md5')) == "IsHash('md5')"
    # boundary / negative cases: wrong length and non-hex characters
    assert 'd41d8cd98f00b204e9800998ecf8427e' != IsHash('sha256')
    assert 'z41d8cd98f00b204e9800998ecf8427e' != IsHash('md5')
    assert 'not-a-hash' != IsHash('md5')


def test_is_regex_public_example():
    from dirty_equals import IsRegex

    # explicit example from the public requirement
    assert 'abc123' == IsRegex(r'^[a-z]+\d+$')
    # repr formats from the public requirement
    assert repr(IsRegex(r'^\d+$')) == "IsRegex('^\\\\d+$')"
    assert repr(IsRegex(r'^[a-z]+$', re.IGNORECASE)) == "IsRegex('^[a-z]+$', re.IGNORECASE)"
    # flags affect matching; negative case
    assert 'ABC' == IsRegex(r'^[a-z]+$', re.IGNORECASE)
    assert 'ABC' != IsRegex(r'^[a-z]+$')
    assert 'abc' != IsRegex(r'^\d+$')
