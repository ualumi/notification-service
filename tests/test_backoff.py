def test_exponential_backoff_sequence() -> None:
    base = 5
    assert [base * (2**retry) for retry in range(5)] == [5, 10, 20, 40, 80]

