#!/usr/bin/env python3
"""Gate: a CI job installs PyPI/npm code only at the level it may (#1037).

Option A, decided on the issue: two levels.

* Level 1 -- the job holds a secret other than GITHUB_TOKEN, or any write
  permission. It installs only from a requirements file that carries a
  SHA-256 for every requirement (`pip install --require-hashes -r ...`) or
  from a lockfile (`npm ci`). A registry cannot then choose which bytes run
  next to the credential.
* Level 2 -- every other job names an exact version (`pyyaml==6.0.3`) or
  installs from a file that does. Renovate can bump the pin.

A `pip install` with a version and no hash is still level 2: the registry
chooses the file, and a job with a credential must not accept that.

Usage:
    python3 scripts/check-job-installs.py            # report-only, exit 0
    python3 scripts/check-job-installs.py --strict   # exit 1 on a finding

The report-only form is the first step of the ruling. The pytest suite runs
--strict, which is a required check, once every site in this repository
meets the rule.
"""
from __future__ import annotations

import argparse
import os
import re
import shlex
import sys
from pathlib import Path

import yaml


class LineLoader(yaml.SafeLoader):
    """SafeLoader that records the source line of every mapping key."""


def _construct_mapping(loader, node, deep=False):
    mapping = yaml.SafeLoader.construct_mapping(loader, node, deep)
    mapping["__lines__"] = {
        key.value: key.start_mark.line + 1 for key, _ in node.value
        if isinstance(key.value, str)
    }
    return mapping


LineLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"

PIP_OPTIONS_WITH_VALUE = {
    "--target", "-t", "--prefix", "--root", "--python", "--platform",
    "--index-url", "-i", "--extra-index-url", "--find-links", "-f",
    "--trusted-host", "--cert", "--client-cert", "--proxy", "--retries",
    "--timeout", "--exists-action", "--log", "--cache-dir", "--src",
}
PIP_FLAGS = {
    "-q", "--quiet", "-v", "--verbose", "-U", "--upgrade", "--user",
    "--no-deps", "--no-cache-dir", "--pre", "--prefer-binary",
    "--disable-pip-version-check", "--no-input", "--no-warn-script-location",
    "--no-warn-conflicts", "--break-system-packages", "--force-reinstall",
    "--ignore-installed", "--no-compile", "--no-build-isolation",
    "--use-pep517", "--check-build-dependencies", "--compile", "-c",
    "--no-index", "--isolated", "--require-virtualenv",
}
PIP_FILE_OPTIONS = {"-r", "--requirement", "--constraint"}


def annotation(path: Path, line: int, message: str) -> str:
    """One GitHub annotation, and the same line a local run can read."""
    try:
        rel = path.relative_to(ROOT)
    except ValueError:
        rel = path
    if os.environ.get("GITHUB_ACTIONS"):
        return f"::error file={rel},line={line}::{message}"
    return f"{rel}:{line}: {message}"


def job_level(job: dict, workflow: dict) -> int:
    """1 when the job can reach a credential or a write token, else 2."""
    permissions = job.get("permissions", workflow.get("permissions"))
    if isinstance(permissions, str):
        if permissions == "write-all":
            return 1
    elif isinstance(permissions, dict):
        if any(str(value).lower() == "write" for value in permissions.values()):
            return 1
    text = yaml.safe_dump(job, default_flow_style=False)
    if re.search(r"secrets\s*:\s*inherit\b", text):
        return 1
    secrets = {
        name for name in re.findall(r"secrets\.([A-Za-z_][A-Za-z0-9_-]*)", text)
        if name.upper() != "GITHUB_TOKEN"
    }
    return 1 if secrets else 2


REQUIREMENT_LINE = re.compile(
    r"^([A-Za-z0-9][A-Za-z0-9._-]*)\s*(==|===|~=|>=|<=|>|<|!=)\s*([^\s\\;]+)")


def requirements_mode(path: Path) -> str:
    """'hashed', 'pinned' or 'unpinned' for a requirements file.

    pip turns hash checking on for the whole file as soon as one requirement
    carries --hash, so a file is only hash-verified when every requirement
    line carries one. A continuation line belongs to the requirement above.
    """
    if not path.is_file():
        return "missing"
    requirements = []
    current = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("-"):
            if current is not None and line.startswith("--hash="):
                current["hashes"] += 1
            continue
        match = REQUIREMENT_LINE.match(line)
        if match:
            current = {"name": match.group(1), "op": match.group(2),
                       "version": match.group(3), "hashes": 0}
            requirements.append(current)
        else:
            current = None
    if not requirements:
        return "unpinned"
    if all(item["hashes"] for item in requirements):
        return "hashed"
    if all(item["op"] == "==" for item in requirements):
        return "pinned"
    return "unpinned"


class Findings:
    def __init__(self) -> None:
        self.items: list[str] = []

    def add(self, path: Path, line: int, message: str) -> None:
        self.items.append(annotation(path, line, message))


def install_lines(run: str) -> list[tuple[int, str]]:
    """The shell lines of one run step that invoke a package installer."""
    found = []
    for number, line in enumerate(run.splitlines(), 1):
        # Join a backslash continuation: the install command and its arguments
        # are one logical shell line.
        if found and found[-1][1].rstrip().endswith("\\"):
            previous_number, previous = found[-1]
            found[-1] = (previous_number, previous.rstrip()[:-1] + " " + line.strip())
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if re.search(r"(?:^|[;&|]\s*|\b)(?:python3?\s+-m\s+)?pip3?\s+install\b", line):
            found.append((number, line))
        elif re.search(r"(?:^|[;&|]\s*)npm\s+(?:install|i|ci)\b", line):
            found.append((number, line))
        elif re.search(r"(?:^|[;&|]\s*)npx\s+", line):
            found.append((number, line))
    return found


def shell_words(line: str) -> list[str]:
    try:
        return shlex.split(line, comments=True)
    except ValueError:
        return line.split()


def pip_arguments(words: list[str]) -> list[str] | None:
    # Stop at a shell control operator: `... | tee`, `... && python3 -m pytest`
    # and `... || echo` put another command after the install, not an argument.
    for stop in ("&&", "||", "|", ";", "&"):
        while stop in words:
            words = words[:words.index(stop)]
    for index, word in enumerate(words):
        if word in {"pip", "pip3"} and index + 1 < len(words) and words[index + 1] == "install":
            return words[index + 2:]
        if word in {"python", "python3"} and words[index + 1:index + 3] == ["-m", "pip"] \
                and words[index + 3:index + 4] == ["install"]:
            return words[index + 4:]
    return None


def check_pip(path: Path, line_no: int, text: str, level: int,
              findings: Findings, root: Path) -> None:
    args = pip_arguments(shell_words(text))
    if args is None:
        return
    require_hashes = "--require-hashes" in args
    files: list[str] = []
    packages: list[str] = []
    unknown: list[str] = []
    index = 0
    while index < len(args):
        arg = args[index]
        if arg in PIP_FILE_OPTIONS:
            if index + 1 < len(args):
                files.append(args[index + 1])
                index += 2
                continue
            unknown.append(arg)
        elif arg in PIP_OPTIONS_WITH_VALUE:
            index += 2
            continue
        elif arg.startswith("--requirement=") or arg.startswith("--constraint="):
            files.append(arg.split("=", 1)[1])
        elif arg.startswith("-"):
            if arg not in PIP_FLAGS and arg != "--require-hashes":
                unknown.append(arg)
        elif arg in {"install"}:
            pass
        else:
            packages.append(arg)
        index += 1

    if unknown:
        findings.add(path, line_no,
                     f"cannot tell what this pip install admits ({' '.join(unknown)}); "
                     "write it in the form the check understands: "
                     "pip install [--require-hashes] [-r file] [name==version ...]")
        return
    if level == 1 and not require_hashes:
        findings.add(path, line_no,
                     "a job with a credential or write permission installs from PyPI "
                     "without --require-hashes; use a hashed requirements file (#1037)")
        return
    if level == 1 and packages:
        findings.add(path, line_no,
                     "a job with a credential or write permission installs "
                     f"{', '.join(packages)} from PyPI by name; use a hashed "
                     "requirements file (#1037)")
        return
    if level == 1 and not files:
        findings.add(path, line_no,
                     "a job with a credential or write permission installs from PyPI "
                     "with no requirements file; use a hashed requirements file (#1037)")
        return
    for name in files:
        target = (root / name).resolve()
        mode = requirements_mode(target)
        if mode == "missing":
            findings.add(path, line_no, f"requirements file {name} is missing")
        elif level == 1 and mode != "hashed":
            findings.add(path, line_no,
                         f"{name} has no SHA-256 for every requirement, so a job with "
                         "a credential installs unverified bytes; run "
                         "scripts/hash-requirements.sh " + name + " (#1037)")
        elif level == 2 and mode == "unpinned":
            findings.add(path, line_no,
                         f"{name} names a version other than ==, or no version; pin an "
                         "exact version so Renovate can bump it (#1037)")
    for spec in packages:
        if "==" not in spec:
            findings.add(path, line_no,
                         f"{spec} is installed with no exact version; pin {spec}==<version> "
                         "so Renovate can bump it (#1037)")


def check_npm(path: Path, line_no: int, text: str, level: int, job: dict,
              step: dict, findings: Findings, root: Path) -> None:
    words = shell_words(text)
    if "npx" in words:
        index = words.index("npx")
        packages = [arg for arg in words[index + 1:] if not arg.startswith("-")]
        for spec in packages[:1]:
            if "@" not in spec.lstrip("@"):
                findings.add(path, line_no,
                             f"npx {spec} runs the newest upload; pin {spec}@<version> (#1037)")
        return
    for index, word in enumerate(words):
        if word != "npm" or index + 1 >= len(words):
            continue
        command = words[index + 1]
        args = words[index + 2:]
        if command == "ci":
            directory = Path(
                step.get("working-directory")
                or job.get("defaults", {}).get("run", {}).get("working-directory")
                or ".")
            if not (root / directory / "package-lock.json").is_file() \
                    and not (root / directory / "npm-shrinkwrap.json").is_file():
                findings.add(path, line_no,
                             f"npm ci in {directory} has no committed lockfile (#1037)")
            return
        if command in {"install", "i"}:
            if level == 1:
                findings.add(path, line_no,
                             "a job with a credential or write permission installs with "
                             "npm install; use npm ci from a committed lockfile (#1037)")
                return
            packages = [arg for arg in args if not arg.startswith("-")]
            if not packages:
                findings.add(path, line_no,
                             "npm install resolves the whole tree at run time; use npm ci "
                             "from a committed lockfile (#1037)")
            for spec in packages:
                if "@" not in spec.lstrip("@"):
                    findings.add(path, line_no,
                                 f"{spec} has no exact version; pin {spec}@<version> or "
                                 "use npm ci (#1037)")
            return
        if command == "exec":
            args = args[1:] if args and args[0] == "--" else args
        else:
            continue
        packages = [arg for arg in args if not arg.startswith("-")]
        for spec in packages:
            if "@" not in spec.lstrip("@"):
                findings.add(path, line_no,
                             f"npx {spec} runs the newest upload; pin {spec}@<version> (#1037)")
        return


def run_steps(document: dict):
    """Yield (job, step, run line, run text) for every run step."""
    for job in (document.get("jobs") or {}).values():
        if not isinstance(job, dict):
            continue
        for step in job.get("steps") or []:
            if not isinstance(step, dict) or "run" not in step:
                continue
            yield job, step, (step.get("__lines__") or {}).get("run", 1), str(step["run"])


def check(workflow_dir: Path, root: Path | None = None) -> Findings:
    findings = Findings()
    repo_root = root or (workflow_dir.parent.parent if workflow_dir.name == "workflows"
                         else workflow_dir)
    for path in sorted(workflow_dir.glob("*.yml")):
        document = yaml.load(path.read_text(encoding="utf-8"), Loader=LineLoader)
        if not isinstance(document, dict):
            continue
        for job, step, start, run_text in run_steps(document):
            level = job_level(job, document)
            for offset, text in install_lines(run_text):
                line_no = start + offset - 1
                if re.search(r"(?:^|[;&|]\s*)npm\s+(?:install|i|ci)\b", text) \
                        or re.search(r"(?:^|[;&|]\s*)npx\s+\S", text):
                    check_npm(path, line_no, text, level, job, step, findings,
                              repo_root)
                else:
                    check_pip(path, line_no, text, level, findings, repo_root)
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true",
                        help="exit 1 on any finding (default: report only)")
    parser.add_argument("--workflows", type=Path, default=WORKFLOWS)
    args = parser.parse_args()
    findings = check(args.workflows)
    if findings.items:
        print(f"{len(findings.items)} install site(s) outside the #1037 rule:")
        print("\n".join(findings.items))
    else:
        print("every PyPI and npm install meets the #1037 two-level rule")
    return 1 if findings.items and args.strict else 0


if __name__ == "__main__":
    sys.exit(main())