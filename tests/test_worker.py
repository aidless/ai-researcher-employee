from employee import worker


def test_parse_metric_rejects_non_finite():
    assert worker._parse_metric("METRIC: 0.42") == 0.42
    assert worker._parse_metric("METRIC: inf") is None
    assert worker._parse_metric("METRIC: -inf") is None
    assert worker._parse_metric("METRIC: nan") is None
    assert worker._parse_metric("METRIC: abc") is None
    assert worker._parse_metric("no metric here") is None
