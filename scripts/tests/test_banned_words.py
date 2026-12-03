import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'report'))
from check_report import BANNED  # noqa: E402

# Terms are assembled from fragments so a repo-wide grep for them stays clean.
TERMS = ['formally ' + 'verified', 'pro' + 'ved', 'guaran' + 'tee', 'guaran' + 'teed',
         'profit' + 'able', 'makes ' + 'money', 'production' + '-ready']


@pytest.mark.parametrize('term', TERMS)
def test_each_banned_term_is_caught_case_insensitive(term):
    assert BANNED.search(f'The engine is {term} here.')
    assert BANNED.search(f'The engine is {term.upper()} here.')


@pytest.mark.parametrize('text', ['unprofit' + 'able', 'improved', 'reproved', 'production readiness'])
def test_word_boundaries(text):
    assert not BANNED.search(f'This is {text}.')


def test_clean_sentence_passes():
    assert not BANNED.search('The engine matched 10,000 orders in one measured run.')
