from common.text import title_key


def test_title_key_ignores_case_punctuation_and_spaces():
    assert title_key("Chicken Casserole!") == title_key("chicken   casserole") == "chicken casserole"
    assert title_key("Mom's Apple-Pie") == "moms apple pie"
