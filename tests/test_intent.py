import pytest

from core.intent import EMPTY, SUMMARY, TASK, classify


@pytest.mark.parametrize("text", [None, "", "   \n "])
def test_blank_request_is_empty(text):
    assert classify(text) == EMPTY


@pytest.mark.parametrize("text", [
    "Give me a summary of this data",
    "explain the sales file",
    "what is in this dataset?",
    "Overview please",
    "kya hua is file mein?",
    "samjhao ye data kya hai",
])
def test_summary_requests(text):
    assert classify(text) == SUMMARY


@pytest.mark.parametrize("text", [
    "remove duplicate rows",
    "Filter amount above 100",
    "rename Amt to Amount",
    "summarise and then delete blank rows",   # action word wins over summary word
    "clean this file",
    "sort by date",
])
def test_action_requests_are_tasks(text):
    assert classify(text) == TASK


def test_unknown_request_is_a_task():
    assert classify("make it pretty") == TASK


@pytest.mark.parametrize("text", [
    "summarybox settings",          # whole word only
    "runway analysis",
    "overviewing things",
])
def test_partial_words_do_not_match(text):
    assert classify(text) == TASK
