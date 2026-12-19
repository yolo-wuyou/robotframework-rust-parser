from concurrent.futures import ThreadPoolExecutor
import gc
from io import BytesIO, StringIO
from itertools import islice
import weakref

import pytest

from differential import freeze, reference
from robot.conf import Languages
from robot.errors import DataError
import robotframework_rust_parser as candidate


TEXT = "*** Test Cases ***\nCase {}\n    Log    hello 🦀\n"
MIXED = [
    "", "\n", TEXT.format(2),
    "*** Test Cases ***\nT\n    Log    ${CURDIR}\n    ...    1\n",
    "| *** Tasks *** |\n| 中文 |\n| | Log | café |\n",
    "Language: fi\n*** Testit ***\nEsimerkki\n    Log    ok\n",
    "*** Test Cases ***\nBad\n    IF    1\n    CONTINUE\n",
    TEXT.format("\ud800"), TEXT.format(2),
]


def name(model):
    return model.sections[0].body[0].name


@pytest.mark.parametrize("threads,size", [(1, 32), (8, 1), (8, 2), (3, 4), (2, 32)])
@pytest.mark.parametrize("simple", [False, True])
@pytest.mark.parametrize("curdir", [None, "/tmp/a"])
def test_order_values_and_ownership(threads, size, simple, curdir):
    stream = candidate.iter_models(iter(MIXED), data_only=simple, curdir=curdir,
                                   threads=threads, batch_size=size)
    actual = list(stream)
    expected = [freeze(reference.get_model(text, simple, curdir)) for text in MIXED]
    assert [freeze(m) for m in actual] == expected
    actual[2].sections[0].body.clear()
    assert freeze(actual[-1]) == expected[-1]
    assert list(stream) == []


@pytest.mark.parametrize("options,error", [
    ({"threads": 0}, ValueError), ({"threads": -1}, ValueError),
    ({"batch_size": 0}, ValueError), ({"batch_size": -1}, ValueError),
    ({"batch_size": 1.2}, TypeError), ({"threads": "2"}, TypeError),
])
def test_invalid_arguments_do_not_consume(options, error):
    def sources():
        raise AssertionError("invalid arguments consumed the input")
        yield
    with pytest.raises(error):
        list(candidate.iter_models(sources(), **options))


@pytest.mark.parametrize("threads,size,limit", [(1, 32, 1), (8, 3, 3), (3, 1, 1)])
def test_never_reads_past_window(threads, size, limit):
    reads = []

    def inputs():
        for i in range(20):
            reads.append(i)
            yield TEXT.format(i)
        raise AssertionError("read past the requested prefix")

    stream = candidate.iter_models(inputs(), threads=threads, batch_size=size)
    assert not reads
    first = next(stream)
    assert len(reads) == limit
    assert name(first) == "Case 0"
    assert [name(m) for m in islice(stream, limit - 1)] == [f"Case {i}" for i in range(1, limit)]
    assert len(reads) == limit
    assert name(next(stream)) == f"Case {limit}"
    assert len(reads) == 2 * limit
    stream.close()
    assert len(reads) == 2 * limit
    assert name(first) == "Case 0"


@pytest.mark.parametrize("threads", [1, 4])
def test_stream_lifetime_and_ownership(threads):
    outside = BytesIO(TEXT.format(3).encode())

    def generate():
        for i in range(3):
            # Advancing this generator invalidates the previous source.
            with StringIO(TEXT.format(i)) as stream:
                yield stream
        yield outside

    assert [name(m) for m in candidate.iter_models(generate(), threads=threads)] == [
        f"Case {i}" for i in range(4)
    ]
    assert not outside.closed


def test_read_error_ends_window_and_preserves_prior_results(tmp_path):
    missing = tmp_path / "absent.robot"
    inputs = [TEXT.format(i) for i in range(3)] + [missing, TEXT.format(5)]
    stream = candidate.iter_models(inputs, threads=3, batch_size=2)
    assert [name(next(stream)), name(next(stream))] == ["Case 0", "Case 1"]
    with pytest.raises(DataError) as original:
        reference.get_model(missing)
    with pytest.raises(DataError) as actual:
        next(stream)
    assert str(actual.value) == str(original.value)
    assert list(stream) == []


@pytest.mark.parametrize("threads", [1, 4])
def test_language_state_and_empty_input(threads):
    assert list(candidate.iter_models([], threads=threads)) == []
    texts = ["Language: fi\n*** Testit ***\nT\n    Log    ok\n", "*** Testit ***\nT2\n    Log    ok\n"]
    for shared in (False, True):
        one = Languages() if shared else None
        other = Languages() if shared else None
        models = candidate.iter_models(texts, lang=one, threads=threads)
        for text, m in zip(texts, models, strict=True):
            assert freeze(m) == freeze(reference.get_model(text, lang=other))


def test_consumed_models_are_released():
    stream = candidate.iter_models((TEXT.format(i) for i in range(10)), threads=4, batch_size=3)
    previous = weakref.ref(next(stream))
    current = next(stream)
    gc.collect()
    assert previous() is None
    assert name(current) == "Case 1"


def test_independent_iterators():
    def run(offset):
        items = (TEXT.format(offset + i) for i in range(12))
        return [name(m) for m in candidate.iter_models(items, batch_size=5, threads=2)]
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(run, [0, 20, 40]))
    for start, names in zip([0, 20, 40], results, strict=True):
        assert names == [f"Case {start+i}" for i in range(12)]
