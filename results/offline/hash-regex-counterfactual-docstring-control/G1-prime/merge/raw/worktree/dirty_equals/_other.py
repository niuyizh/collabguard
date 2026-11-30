import json
import re
<<<<<<< HEAD
from typing import Any, Callable, Dict, Pattern, TypeVar, overload
=======
from typing import Any, Callable, TypeVar, overload
>>>>>>> coder_b
from uuid import UUID

from ._base import DirtyEquals
from ._utils import Omit, plain_repr

try:
    from typing import Literal
except ImportError:
    from typing_extensions import Literal  # type: ignore[misc]


class IsUUID(DirtyEquals[UUID]):
    """
    A class that checks if a value is a valid UUID, optionally checking UUID version.
    """

    def __init__(self, version: Literal[None, 1, 2, 3, 4, 5] = None):
        """
        Args:
            version: The version of the UUID to check, if omitted, all versions are accepted.

        ```py title="IsUUID"
        import uuid
        from dirty_equals import IsUUID

        assert 'edf9f29e-45c7-431c-99db-28ea44df9785' == IsUUID
        assert 'edf9f29e-45c7-431c-99db-28ea44df9785' == IsUUID(4)
        assert 'edf9f29e45c7431c99db28ea44df9785' == IsUUID(4)
        assert 'edf9f29e-45c7-431c-99db-28ea44df9785' != IsUUID(5)
        assert uuid.uuid4() == IsUUID(4)
        ```
        """
        self.version = version
        super().__init__(version or plain_repr('*'))

    def equals(self, other: Any) -> bool:
        if isinstance(other, UUID):
            uuid = other
        elif isinstance(other, str):
            uuid = UUID(other)
            if self.version is not None and uuid.version != self.version:
                return False
        else:
            return False

        if self.version:
            return uuid.version == self.version
        else:
            return True


AnyJson = object
JsonType = TypeVar('JsonType', AnyJson, Any)


class IsJson(DirtyEquals[JsonType]):
    """
    A class that checks if a value is a JSON object, and check the contents of the JSON.
    """

    @overload
    def __init__(self, expected_value: JsonType = AnyJson):
        ...

    @overload
    def __init__(self, **expected_kwargs: Any):
        ...

    def __init__(self, expected_value: JsonType = AnyJson, **expected_kwargs: Any):
        """
        Args:
            expected_value: Value to compare the JSON to, if omitted, any JSON is accepted.
            **expected_kwargs: Keyword arguments forming a dict to compare the JSON to,
                `expected_value` and `expected_kwargs` may not be combined.

        As with any `dirty_equals` type, types can be nested to provide more complex checks.

        !!! note
            Like [`IsInstance`][dirty_equals.IsInstance], `IsJson` can be parameterized or initialised with a value -
            `IsJson[xyz]` is exactly equivalent to `IsJson(xyz)`.

            This allows usage to be analogous to type hints.


        ```py title="IsJson"
        from dirty_equals import IsJson, IsStrictDict, IsPositiveInt

        assert '{"a": 1, "b": 2}' == IsJson
        assert '{"a": 1, "b": 2}' == IsJson(a=1, b=2)
        assert '{"a": 1}' != IsJson(a=2)
        assert 'invalid json' != IsJson
        assert '{"a": 1}' == IsJson(a=IsPositiveInt)
        assert '"just a quoted string"' == IsJson('just a quoted string')

        assert '{"a": 1, "b": 2}' == IsJson[IsStrictDict(a=1, b=2)]
        assert '{"b": 2, "a": 1}' != IsJson[IsStrictDict(a=1, b=2)]
        ```
        """
        if expected_kwargs:
            if expected_value is not AnyJson:
                raise TypeError('IsJson requires either an argument or kwargs, not both')
            self.expected_value: Any = expected_kwargs
        else:
            self.expected_value = expected_value
        super().__init__(plain_repr('*') if expected_value is AnyJson else expected_value)

    def __class_getitem__(cls, expected_type: JsonType) -> 'IsJson[JsonType]':
        return cls(expected_type)

    def equals(self, other: Any) -> bool:
        if isinstance(other, (str, bytes)):
            v = json.loads(other)
            if self.expected_value is AnyJson:
                return True
            else:
                return v == self.expected_value
        else:
            return False


class FunctionCheck(DirtyEquals[Any]):
    """
    Use a function to check if a value "equals" whatever you want to check
    """

    def __init__(self, func: Callable[[Any], bool]):
        """
        Args:
            func: callable that takes a value and returns a bool.

        ```py title="FunctionCheck"
        from dirty_equals import FunctionCheck

        def is_even(x):
            return x % 2 == 0

        assert 2 == FunctionCheck(is_even)
        assert 3 != FunctionCheck(is_even)
        ```
        """
        self.func = func
        super().__init__(plain_repr(func.__name__))

    def equals(self, other: Any) -> bool:
        return self.func(other)


<<<<<<< HEAD
_HASH_LENGTHS: Dict[str, int] = {
    'md5': 32,
    'sha1': 40,
    'sha224': 56,
    'sha256': 64,
    'sha384': 96,
    'sha512': 128,
}
_HASH_REGEXES: Dict[int, Pattern[str]] = {
    length: re.compile(f'[0-9a-f]{{{length}}}', re.IGNORECASE) for length in set(_HASH_LENGTHS.values())
}


class IsHash(DirtyEquals[str]):
    """
    A class that checks if a value is a valid hash of a given algorithm.
    """

    __slots__ = 'algorithm', 'hash_length'

    def __init__(self, algorithm: str):
        """
        Args:
            algorithm: The hash algorithm to check, one of `md5`, `sha1`, `sha224`, `sha256`, `sha384`, `sha512`.

        ```py title="IsHash"
        from dirty_equals import IsHash

        assert 'd41d8cd98f00b204e9800998ecf8427e' == IsHash('md5')
        assert 'da39a3ee5e6b4b0d3255bfef95601890afd80709' == IsHash('sha1')
        assert 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855' == IsHash('sha256')
        assert 'not a hash' != IsHash('md5')
        ```
        """
        algorithm_lower = algorithm.lower()
        try:
            hash_length = _HASH_LENGTHS[algorithm_lower]
        except KeyError:
            raise ValueError(
                f'Unsupported hash algorithm {algorithm!r}, supported algorithms are: '
                f'{", ".join(sorted(_HASH_LENGTHS))}'
            ) from None
        self.algorithm = algorithm
        self.hash_length = hash_length
        super().__init__(algorithm)
=======
class IsRegex(DirtyEquals[str]):
    """
    A class that checks if a value is a string which matches a regular expression.

    `re.match` is used, so the pattern only needs to match the start of the string, use `$` (or `\\Z`)
    at the end of the pattern if you want to require the whole string to match.
    """

    def __init__(self, pattern: str, flags: int = 0):
        """
        Args:
            pattern: The regular expression to match against, as a string.
            flags: Optional flags to pass to `re.compile`, e.g. `re.IGNORECASE`.

        ```py title="IsRegex"
        import re
        from dirty_equals import IsRegex

        assert 'foobar' == IsRegex('foo')
        assert 'foobar' != IsRegex('bar')
        assert '123' == IsRegex(r'^\\d+$')
        assert '123a' != IsRegex(r'^\\d+$')
        assert 'FOOBAR' == IsRegex('^[a-z]+$', re.IGNORECASE)
        assert 123 != IsRegex(r'^\\d+$')
        ```
        """
        self.pattern = pattern
        self.flags = flags
        self._compiled = re.compile(pattern, flags)
        super().__init__(pattern, plain_repr(repr(re.RegexFlag(flags))) if flags else Omit)
>>>>>>> coder_b

    def equals(self, other: Any) -> bool:
        if not isinstance(other, str):
            return False
<<<<<<< HEAD
        return bool(_HASH_REGEXES[self.hash_length].fullmatch(other))
=======
        return bool(self._compiled.match(other))


class IsHash(DirtyEquals[str]):
    """temp stub"""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)

    def equals(self, other):
        return False
>>>>>>> coder_b
