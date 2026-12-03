"""The publisher signs with rpm's own %__gpg_sign_cmd.

ubuntu-latest moved to 26.04 with rpm 6.0.1. The hand-written
`%__gpg_sign_cmd %{__gpg} gpg --batch ...` carried a literal "gpg" argv[0],
which rpm 6 passes to gpg as an argument: ORAS bootstrap run 47061767077
logged "gpg: Note: '--batch' is not considered an option" for every RPM and
signed none. rpm's default command is correct on rpm 4.18 and 6.x; extra
flags go in %_gpg_sign_cmd_extra_args.
"""
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[1] / '.github/workflows/publish-build-chain-rpms.yml'


def test_no_hand_written_sign_command():
    text = WORKFLOW.read_text()
    code = [line for line in text.splitlines() if not line.lstrip().startswith('#')]
    assert not any('%__gpg_sign_cmd' in line for line in code)
    assert sum('%_gpg_sign_cmd_extra_args --batch --use-agent' in line for line in code) == 3
