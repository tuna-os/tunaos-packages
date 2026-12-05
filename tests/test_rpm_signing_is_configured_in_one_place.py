"""RPM signing macros come from scripts/configure-rpm-signing.sh, nowhere else.

ubuntu-latest moved to 26.04 with rpm 6.0.1. Six workflows hand-wrote
`%__gpg_sign_cmd %{__gpg} gpg --batch ...`; the literal "gpg" argv[0] that
rpm 4.18 tolerated is passed to gpg as an argument by rpm 6, so ORAS
bootstrap run 47061767077 signed no RPM. rpm's default command is right on
both versions; the one helper adds only %_gpg_sign_cmd_extra_args.
"""
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / 'scripts' / 'configure-rpm-signing.sh'
SOURCES = sorted((ROOT / '.github' / 'workflows').glob('*.yml')) + [
    ROOT / 'scripts' / 'generate-distributed-workflow.py']


def code_lines(path):
    return [line for line in path.read_text().splitlines() if not line.lstrip().startswith('#')]


def test_no_workflow_hand_writes_the_sign_command():
    offenders = [p.name for p in SOURCES if any('__gpg_sign_cmd' in line for line in code_lines(p))]
    assert offenders == []


def test_every_workflow_that_writes_rpm_macros_uses_the_helper():
    for path in SOURCES:
        lines = code_lines(path)
        if any('rpmmacros' in line and '_gpg_name' in line for line in lines):
            raise AssertionError(f'{path.name} writes signing macros itself; '
                                 'call scripts/configure-rpm-signing.sh')


def test_the_helper_writes_rpms_own_command_with_extra_args(tmp_path):
    env = dict(os.environ, HOME=str(tmp_path))
    subprocess.run(['bash', str(HELPER), '629BE6EA45188366'], env=env, check=True)
    macros = (tmp_path / '.rpmmacros').read_text()
    assert '%_gpg_name 629BE6EA45188366' in macros
    assert '%_gpg_sign_cmd_extra_args --batch --use-agent' in macros
    assert '__gpg_sign_cmd' not in macros


def test_the_helper_refuses_something_that_is_not_a_key_id(tmp_path):
    env = dict(os.environ, HOME=str(tmp_path))
    for bad in ['', 'x; rm -rf /', '%{__gpg}']:
        result = subprocess.run(['bash', str(HELPER), bad], env=env, capture_output=True)
        assert result.returncode != 0
    assert not (tmp_path / '.rpmmacros').exists()


def test_rpm_expands_the_helper_macros(tmp_path):
    """Where rpm is installed, the macros parse and keep rpm's default command."""
    import shutil
    if not shutil.which('rpm'):
        return
    env = dict(os.environ, HOME=str(tmp_path))
    subprocess.run(['bash', str(HELPER), '629BE6EA45188366'], env=env, check=True)
    out = subprocess.run(['rpm', '--eval', '%{_gpg_name} %{_gpg_sign_cmd_extra_args}'],
                         env=env, capture_output=True, text=True, check=True).stdout
    assert re.fullmatch(r'629BE6EA45188366 --batch --use-agent\s*', out)
