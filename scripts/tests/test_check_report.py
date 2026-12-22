import importlib.util
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / 'report'))
spec = importlib.util.spec_from_file_location('check_report', Path(__file__).parents[1] / 'report' / 'check_report.py')
check_report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_report)


@pytest.mark.parametrize('text', [
    'The strategy is profitable.', 'PROFITABLE after costs', 'It makes money.', 'this Makes  Money',
    'The engine is production-ready.', 'Production Ready', 'production ready engine',
    'formally verified', 'we proved it', 'no guarantee',
    'It made money.', 'does not make money', 'a proven strategy', 'Proven  Strategy', 'returns are guaranteed',
])
def test_overclaiming_wording_is_rejected(text):
    assert check_report.BANNED.search(text), text


@pytest.mark.parametrize('text', ['profit', 'net profit after costs', 'production', 'production deployment', 'money market rates', 'a proven bound', 'market maker money'])
def test_harmless_wording_passes(text):
    assert not check_report.BANNED.search(text), text
