"""Build byosh, grade its published behavior, and write result.json."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parent.parent
BINARY = ROOT / "build/byosh"
BUILD_TIMEOUT = 30
TEST_TIMEOUT = 2
OUTPUT_LIMIT = 64 * 1024
CWD = "{cwd}"
GRADER_VERSION = "2.0"


@dataclass(frozen=True)
class Case:
    name: str
    commands: str
    stdout: str = ""
    code: int = 0
    diagnostic: bool = False
    dirs: tuple[str, ...] = ()
    setup: dict[str, str] = field(default_factory=dict)
    files: dict[str, str | None] = field(default_factory=dict)


STAGES = (
    ("1", "Command Execution", (
        Case("run external command", "uname\n", "Linux\n"),
        Case("run command by path", "./tool\n", "from path\n",
             setup={"tool": "#!/bin/sh\nprintf 'from path\\n'\n"}),
        Case("multiple commands and blank line", "uname\n\npwd\n", f"Linux\n{CWD}\n"),
        Case("final line without newline", "uname", "Linux\n"),
        Case("empty input", ""),
    )),
    ("2", "Argument Parsing", (
        Case("arguments separated by spaces and tabs",
             "\t  printf\t'<%s>\\n'  alpha\tbeta  \n \t \n", "<alpha>\n<beta>\n"),
        Case("single and double quotes",
             "printf '<%s>\\n' 'two  words' \"three\twords\" \"it's\" 'a\"b'\n",
             "<two  words>\n<three\twords>\n<it's>\n<a\"b>\n"),
        Case("empty arguments and adjacent fragments",
             "printf '<%s>\\n' '' \"\" pre\"two words\"'!'\n",
             "<>\n<>\n<pretwo words!>\n"),
        Case("recover from unclosed quote", "echo 'broken\nuname\n", "Linux\n",
             diagnostic=True),
    )),
    ("3", "Built-in Commands", (
        Case("cd persists for built-in and external commands",
             "pwd\ncd child\npwd\n/bin/pwd\ncd ..\npwd\n",
             f"{CWD}\n{CWD}/child\n{CWD}/child\n{CWD}\n", dirs=("child",)),
        Case("failed cd preserves cwd", "cd missing\npwd\n", f"{CWD}\n",
             diagnostic=True),
        Case("exit with status skips later input", "exit 23\nuname\n", code=23),
        Case("bare exit returns zero", "uname\nfalse\nexit\nuname\n", "Linux\n"),
        Case("invalid exit status allows later commands",
             "exit 256\nexit -1\nexit nope\nexit ''\nexit 0 extra\nuname\n",
             "Linux\n", diagnostic=True),
        Case("EOF after failed command returns zero", "uname\nfalse\n", "Linux\n"),
    )),
    ("4", "Redirection", (
        Case("input and output redirection", 'cat<"input file">"output file"\n',
             setup={"input file": "first\nsecond\n"},
             files={"input file": "first\nsecond\n", "output file": "first\nsecond\n"}),
        Case("truncate existing file", "echo new>log\n",
             setup={"log": "old data\n"}, files={"log": "new\n"}),
        Case("append to existing file", "echo next>>log\n",
             setup={"log": "old\n"}, files={"log": "old\nnext\n"}),
        Case("append creates missing file", "echo first >> log\n",
             files={"log": "first\n"}),
        Case("quoted operators are literal", "echo '<' \">\" '>>'\n", "< > >>\n"),
        Case("redirect built-in and restore stdout", "pwd >where\npwd\n",
             f"{CWD}\n", files={"where": f"{CWD}\n"}),
        Case("redirect built-in input and restore input", "cd child <empty\npwd\n",
             f"{CWD}/child\n", dirs=("child",), setup={"empty": ""}),
        Case("apply redirects left to right", ">first echo final >second\n",
             setup={"first": "old\n"}, files={"first": "", "second": "final\n"}),
        Case("missing redirect target is a syntax error",
             "echo bad > untouched >\nuname\n", "Linux\n", diagnostic=True,
             files={"untouched": None}),
        Case("failed open skips built-in", "exit 9 <missing\nuname\n",
             "Linux\n", diagnostic=True),
    )),
    ("5", "Pipeline", (
        Case("two stages and EOF", "printf 'b\\na\\n'|sort\nuname\n", "a\nb\nLinux\n"),
        Case("three stages drain large input", "seq 1 250000|cat|wc -l\n", "250000\n"),
        Case("reader exits before producer", "yes word | head -n 1\n", "word\n"),
        Case("input redirect overrides pipe",
             "echo pipe | cat <source >out\ncat <out\n", "file\n",
             setup={"source": "file\n"}, files={"out": "file\n"}),
        Case("output redirect overrides pipe", "echo file >out | cat\n",
             files={"out": "file\n"}),
        Case("built-ins run in pipeline children",
             "cd child | cat\npwd\nexit 7 | cat\npwd | cat\n",
             f"{CWD}\n{CWD}\n", dirs=("child",)),
        Case("pipeline processes are reaped before the next command",
             "sh left | sh right\nsh check\n", "reaped\n",
             setup={
                 "left": 'echo "$$" > left.pid\n',
                 "right": 'echo "$$" > right.pid\ncat\n',
                 "check": 'read -r left < left.pid && read -r right < right.pid && '
                          '[ ! -d "/proc/$left" ] && [ ! -d "/proc/$right" ] && '
                          'echo reaped\n',
             }),
        Case("quoted pipe is literal", "echo 'a|b'\n", "a|b\n"),
        Case("empty stage prevents all execution", "echo bad >untouched | | cat\nuname\n",
             "Linux\n", diagnostic=True, files={"untouched": None}),
    )),
)


def execution_env(cwd):
    return {
        "PATH": "/usr/bin:/bin",
        "LC_ALL": "C",
        "HOME": str(cwd),
        "TMPDIR": str(cwd),
        "PWD": str(cwd),
    }


def run(command, cwd, env, input_bytes, timeout):
    # File-backed streams keep a descendant holding stdout/stderr open from
    # blocking the grader itself after the deadline.
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        process = subprocess.Popen(
            command, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=stdout, stderr=stderr,
            start_new_session=True,
        )
        try:
            process.communicate(input=input_bytes, timeout=timeout)
        finally:
            # A timed-out leader may still have children in its process group.
            # Clean up the group on normal exit too, in case it left a child behind.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.stdin.close()
            process.wait()
        stdout.seek(0)
        stderr.seek(0)
        return (process.returncode, stdout.read(OUTPUT_LIMIT + 1),
                stderr.read(OUTPUT_LIMIT + 1))


def preview(data):
    suffix = "…" if len(data) > 240 else ""
    return f"{data[:240]!r}{suffix}"


def check_case(case):
    with tempfile.TemporaryDirectory(prefix="byosh-test-") as temp:
        cwd = Path(temp).resolve()
        for directory in case.dirs:
            (cwd / directory).mkdir()
        for name, content in case.setup.items():
            path = cwd / name
            path.write_text(content, encoding="utf-8")
            if name == "tool":
                path.chmod(0o700)

        code, stdout, stderr = run(
            [BINARY], cwd, execution_env(cwd), case.commands.encode(), TEST_TIMEOUT,
        )
        reasons = []
        expected = case.stdout.replace(CWD, str(cwd)).encode()
        expected_desc = f"exit={case.code}, stdout={preview(expected)}"
        actual_desc = f"exit={code}, stdout={preview(stdout)}"
        if code != case.code:
            reasons.append(f"終了コードは {case.code} を期待、実際は {code}")
        if stdout != expected:
            reasons.append(f"stdout は {preview(expected)} を期待、実際は {preview(stdout)}")
        if len(stderr) > OUTPUT_LIMIT:
            reasons.append("stderr が 64 KiB を超過")
        elif case.diagnostic and not stderr.strip():
            reasons.append("stderr に診断が必要")
        elif not case.diagnostic and stderr:
            reasons.append(f"stderr は空を期待、実際は {preview(stderr)}")
        for name, content in case.files.items():
            path = cwd / name
            if content is None:
                expected_desc += f", file {name}=absent"
                actual_desc += f", file {name}={'present' if path.exists() or path.is_symlink() else 'absent'}"
                if path.exists() or path.is_symlink():
                    reasons.append(f"{name} が作成された")
                continue
            expected_file = content.replace(CWD, str(cwd)).encode()
            expected_desc += f", file {name}={preview(expected_file)}"
            if not path.is_file() or path.is_symlink():
                actual_desc += f", file {name}=missing"
                reasons.append(f"通常ファイル {name} が見つからない")
                continue
            with path.open("rb") as file:
                actual = file.read(OUTPUT_LIMIT + 1)
            actual_desc += f", file {name}={preview(actual)}"
            if actual != expected_file:
                reasons.append(f"{name} は {preview(expected_file)} を期待、実際は {preview(actual)}")
        return " / ".join(reasons) or None, expected_desc, actual_desc


def elapsed(start):
    return round(time.monotonic() - start, 3)


def build():
    start = time.monotonic()
    reason = None
    try:
        with tempfile.TemporaryDirectory(prefix="byosh-build-") as temp:
            code, stdout, stderr = run(
                ["make", "-B", "build"], ROOT, execution_env(Path(temp)), b"", BUILD_TIMEOUT,
            )
        for data in (stdout, stderr):
            if data:
                print(data[:OUTPUT_LIMIT].decode("utf-8", errors="replace"), end="")
        if code:
            reason = f"ビルドの終了コード {code}"
        elif not BINARY.is_file() or not os.access(BINARY, os.X_OK):
            reason = "実行可能な build/byosh が見つからない"
    except subprocess.TimeoutExpired:
        reason = f"ビルドが {BUILD_TIMEOUT} 秒を超過"
    except OSError as error:
        reason = f"ビルドを実行できない: {error}"
    return {"status": "error" if reason else "pass", "reason": reason,
            "duration_seconds": elapsed(start)}


def run_info():
    env = os.environ
    if env.get("GITHUB_ACTIONS") == "true":
        environment = "github-actions"
    elif env.get("CI") == "true":
        environment = "other-ci"
    else:
        environment = "local"
    commit = env.get("GITHUB_SHA")
    if not commit:
        try:
            code, stdout, _ = run(
                ["git", "rev-parse", "HEAD"], ROOT, execution_env(ROOT), b"", 5,
            )
            if code == 0:
                commit = stdout.decode("utf-8", errors="replace").strip() or None
        except OSError:
            commit = None
    return {
        "environment": environment,
        "commit": commit,
        "graded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "grader_version": GRADER_VERSION,
    }


def grade():
    start = time.monotonic()
    build_result = build()
    stages = []
    for stage_id, title, cases in STAGES:
        stage_start = time.monotonic()
        tests = []
        print(f"\nStage {stage_id} — {title}")
        for case in cases:
            test_start = time.monotonic()
            reason = build_result["reason"]
            expected = actual = None
            if reason:
                status = "build_error"
                duration = 0
            else:
                try:
                    reason, expected, actual = check_case(case)
                except subprocess.TimeoutExpired:
                    reason = f"{TEST_TIMEOUT} 秒でタイムアウト（プロセスグループを終了）"
                except OSError as error:
                    reason = f"テスト実行エラー: {error}"
                status = "fail" if reason else "pass"
                duration = elapsed(test_start)
            tests.append({"name": case.name, "status": status, "reason": reason,
                          "expected": expected, "actual": actual,
                          "duration_seconds": duration})
            print(f"  [{status}] {case.name}" + (f" — {reason}" if reason else ""))
        passed = sum(test["status"] == "pass" for test in tests)
        stage_status = "pass" if passed == len(tests) else "fail"
        if build_result["status"] == "error":
            stage_status = "build_error"
        stages.append({"id": stage_id, "title": title, "status": stage_status,
                       "passed": passed, "total": len(tests), "tests": tests,
                       "duration_seconds": elapsed(stage_start)})

    passed = sum(stage["passed"] for stage in stages)
    total = sum(stage["total"] for stage in stages)
    status = "build_error" if build_result["status"] == "error" else (
        "pass" if passed == total else "fail"
    )
    return {
        "schema_version": 2,
        "project": "build-your-own-shell",
        "run": run_info(),
        "build": build_result,
        "summary": {"status": status, "passed": passed, "total": total},
        "stages": stages,
        "duration_seconds": elapsed(start),
    }


def write_summary(result):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    lines = [
        "## Build Your Own Shell",
        "",
        f"Build: **{result['build']['status']}**",
        "",
        "| Stage | Status | Passed |",
        "| --- | --- | ---: |",
    ]
    for stage in result["stages"]:
        lines.append(
            f"| {stage['id']} — {stage['title']} | {stage['status']} "
            f"| {stage['passed']}/{stage['total']} |"
        )
    with Path(path).open("a", encoding="utf-8") as summary:
        summary.write("\n".join(lines) + "\n\n")


def main():
    result = grade()
    output_error = False
    try:
        with tempfile.TemporaryDirectory(dir=ROOT, prefix=".result-") as temp:
            pending = Path(temp) / "result.json"
            pending.write_text(
                json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
            )
            pending.replace(ROOT / "result.json")
    except OSError as error:
        print(f"result.json を書き込めない: {error}")
        output_error = True
    try:
        write_summary(result)
    except OSError as error:
        print(f"Job Summary を書き込めない: {error}")
        output_error = True
    summary = result["summary"]
    print(f"\n{summary['passed']}/{summary['total']} 合格 ({summary['status']})")
    return int(output_error or summary["status"] != "pass")


if __name__ == "__main__":
    raise SystemExit(main())
