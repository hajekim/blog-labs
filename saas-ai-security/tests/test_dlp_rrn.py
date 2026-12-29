"""Offline unit tests for Cloud DLP Korean RRN payload and regex logic."""

from __future__ import annotations

import re

import pytest

from saas_ai_security.dlp_rrn import (
    KR_RRN_HOTWORD_REGEX,
    POST2020_KR_RRN_REGEX,
    build_inspect_payload,
    resolve_project_id,
)


def test_build_inspect_payload_builtin_vs_custom() -> None:
    builtin = build_inspect_payload("sample", include_custom_post2020_rrn=False)
    assert "customInfoTypes" not in builtin["inspectConfig"]
    assert builtin["inspectConfig"]["includeQuote"] is False

    custom = build_inspect_payload("sample", include_custom_post2020_rrn=True)
    custom_types = custom["inspectConfig"]["customInfoTypes"]
    assert len(custom_types) == 1
    assert custom_types[0]["infoType"]["name"] == "CUSTOM_KR_RRN_POST2020"
    assert custom_types[0]["likelihood"] == "UNLIKELY"


@pytest.mark.parametrize(
    ("candidate", "expected"),
    [
        ("210512-3000001", True),
        ("991231-5123456", True),
        ("211312-3000001", False),  # invalid month 13
        ("210532-3000001", False),  # invalid day 32
        ("210512-9000001", False),  # invalid gender/century digit 9
    ],
)
def test_post2020_rrn_regex_date_bounds(candidate: str, expected: bool) -> None:
    matched = bool(re.search(POST2020_KR_RRN_REGEX, candidate))
    assert matched is expected


def test_hotword_regex_matches_korean_and_english_labels() -> None:
    assert re.search(KR_RRN_HOTWORD_REGEX, "주민등록번호: 210512-3000001")
    assert re.search(KR_RRN_HOTWORD_REGEX, "Employee rrn check")
    assert not re.search(KR_RRN_HOTWORD_REGEX, "주문 일련번호: 210512-3000001")


def test_resolve_project_id_fails_fast_on_placeholder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "[YOUR_PROJECT_ID]")
    with pytest.raises(ValueError, match="GOOGLE_CLOUD_PROJECT"):
        resolve_project_id()
