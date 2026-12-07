"""The shared keyword count of the 7.1 search and the chatbot tools (D-10.3-04)."""

from app.text import shared_terms


def test_it_counts_the_different_shared_terms_and_does_not_sort_or_filter():
    """Each caller sorts and filters by its own rule (7.1 drops no-match texts, 8.2 keeps them)."""
    texts = ["Polymer analysis", "Python, Python and Django", "PyTorch and Python models"]
    assert shared_terms("Skills: Python, PyTorch.", texts) == [0, 1, 2]
    # Turkish letters, letter case and stop words do not change the count.
    assert shared_terms("GÖRÜNTÜ İŞLEME ve the", ["goruntu isleme laboratuvari"]) == [2]
    assert shared_terms("", ["Python"]) == [0] and shared_terms("python", []) == []
