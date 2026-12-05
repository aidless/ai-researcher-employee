from employee import journal as J


def test_journal_append_verify(tmp_path):
    log = str(tmp_path / "t.jsonl")
    J.append(log, "idea", {"name": "x"})
    J.append(log, "stage", {"stage": "s1", "promoted": True})
    ok, n = J.verify(log)
    assert ok and n == 2


def test_journal_tamper_detected(tmp_path):
    log = str(tmp_path / "t.jsonl")
    J.append(log, "idea", {"name": "x"})
    with open(log, "a", encoding="utf-8") as f:
        f.write('{"kind":"stage","payload":{},"prev":"WRONG","hash":"00"}\n')
    ok, _ = J.verify(log)
    assert not ok


def test_journal_torn_tail_is_fail_closed(tmp_path):
    log = str(tmp_path / "t.jsonl")
    J.append(log, "idea", {"name": "x"})
    raw = open(log, encoding="utf-8").read()
    with open(log, "w", encoding="utf-8") as f:  # 模拟写入中途崩溃：半行 + 无换行
        f.write(raw[:-7])
    assert J.verify(log) == (False, 0)
    try:
        J.append(log, "stage", {"stage": "s2"})
    except RuntimeError:
        pass
    else:
        raise AssertionError("append 在坏链上必须拒绝")


def test_journal_bad_line_returns_false_not_raise(tmp_path):
    log = str(tmp_path / "t.jsonl")
    for bad in ('{"kind":"a"}\n', "not json\n"):
        open(log, "w", encoding="utf-8").write(bad)
        assert J.verify(log) == (False, 0)
