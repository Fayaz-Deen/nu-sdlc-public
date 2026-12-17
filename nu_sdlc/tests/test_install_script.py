"""install.sh, the one-command installer people run when the repo is shared with them. Every case runs
with --dry-run in a temporary HOME: nothing is installed, the tests only check what it would do."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

CHECKOUT = Path(__file__).resolve().parents[2]
SCRIPT = CHECKOUT / "install.sh"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None or shutil.which("git") is None,
                                reason="needs bash and git")


def run(args, home, *, stdin_script=False, env_extra=None, cwd=None):
    env = {k: v for k, v in os.environ.items() if k not in ("NU_SDLC_DIR", "NU_SDLC_REPO_URL")}
    env.update(HOME=str(home), **(env_extra or {}))
    if stdin_script:       # as `... | bash`: no file behind the script
        return subprocess.run(["bash", "-s", "--", *args], input=SCRIPT.read_text(), capture_output=True,
                              text=True, env=env, cwd=cwd or home, timeout=60)
    return subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, env=env,
                          cwd=cwd or home, timeout=60)


def test_the_script_is_executable_and_valid_bash():
    assert os.access(SCRIPT, os.X_OK)
    assert subprocess.run(["bash", "-n", str(SCRIPT)], capture_output=True).returncode == 0


def test_run_from_a_checkout_it_installs_that_checkout(tmp_path):
    r = run(["--dry-run"], tmp_path)
    assert r.returncode == 0, r.stderr
    assert f"installing from this checkout: {CHECKOUT}" in r.stdout
    assert f"would run: {CHECKOUT}/scripts/install-global.sh" in r.stdout
    assert "would run: git clone" not in r.stdout


def test_piped_it_clones_into_the_chosen_folder(tmp_path):
    target = tmp_path / "tools" / "nu-sdlc"
    r = run(["--dry-run", "--dir", str(target), "--ref", "main"], tmp_path, stdin_script=True,
            env_extra={"NU_SDLC_REPO_URL": "https://example.invalid/nu-sdlc.git"})
    assert r.returncode == 0, r.stderr
    assert f"would run: git clone --quiet --branch main https://example.invalid/nu-sdlc.git {target}" in r.stdout
    assert not target.exists()                          # a dry run changes nothing


def test_piped_it_reuses_an_existing_checkout_and_updates_only_on_request(tmp_path):
    clone = tmp_path / "nu-sdlc"
    subprocess.run(["git", "clone", "-q", "--no-local", str(CHECKOUT), str(clone)], check=True, timeout=120)
    # a CI checkout is a detached HEAD, and so is its clone; a user's checkout is on a branch
    subprocess.run(["git", "-C", str(clone), "checkout", "-q", "-B", "main"], check=True, timeout=60)
    r = run(["--dry-run", "--dir", str(clone)], tmp_path, stdin_script=True)
    assert r.returncode == 0, r.stderr
    assert f"using the existing checkout: {clone}" in r.stdout and "would run: git -C" not in r.stdout
    r = run(["--dry-run", "--dir", str(clone), "--update"], tmp_path, stdin_script=True)
    assert r.returncode == 0, r.stderr
    assert f"would run: git -C {clone} merge --ff-only --quiet FETCH_HEAD" in r.stdout


def test_a_folder_that_is_not_a_checkout_is_never_overwritten(tmp_path):
    other = tmp_path / "nu-sdlc"
    other.mkdir()
    (other / "notes.txt").write_text("mine\n")
    r = run(["--dry-run", "--dir", str(other)], tmp_path, stdin_script=True)
    assert r.returncode == 1 and "is not a nu-sdlc checkout" in r.stderr
    assert (other / "notes.txt").read_text() == "mine\n"


@pytest.mark.parametrize("ref", ["--upload-pack=touch /tmp/x", "a;b", "$(id)", ""])
def test_a_ref_that_is_not_a_plain_name_is_refused(tmp_path, ref):
    r = run(["--dry-run", "--ref", ref], tmp_path, stdin_script=True)
    assert r.returncode == 2 and "plain branch or tag name" in r.stderr


def test_uninstall_removes_only_the_lines_the_installer_added(tmp_path):
    rc = tmp_path / ".zshrc"
    rc.write_text("export A=1\n\n# nu-sdlc -- added by scripts/install-global.sh\nexport NU_SDLC_ASSETS=\"/x\"\n"
                  "alias ll='ls -l'\n")
    r = run(["--uninstall"], tmp_path, env_extra={"PATH": "/usr/bin:/bin"})     # no pipx, no nu-sdlc on this PATH
    assert r.returncode == 0, r.stderr
    assert rc.read_text() == "export A=1\n\nalias ll='ls -l'\n"
    assert "NU_SDLC_ASSETS" in (tmp_path / ".zshrc.nu-sdlc.bak").read_text()


def test_unknown_options_are_refused(tmp_path):
    r = run(["--yes-to-everything"], tmp_path)
    assert r.returncode == 2 and "unknown option" in r.stderr


def test_update_follows_the_branch_the_checkout_is_on(tmp_path):
    clone = tmp_path / "nu-sdlc"
    subprocess.run(["git", "clone", "-q", "--no-local", str(CHECKOUT), str(clone)], check=True, timeout=120)
    subprocess.run(["git", "-C", str(clone), "switch", "-q", "-c", "my-branch"], check=True)
    r = run(["--dry-run", "--dir", str(clone), "--update"], tmp_path, stdin_script=True)
    assert r.returncode == 0, r.stderr
    assert f"would run: git -C {clone} fetch --quiet origin my-branch" in r.stdout


def test_the_user_wide_install_is_optional_because_it_is_a_humans():
    text = (CHECKOUT / "scripts" / "install-global.sh").read_text()
    assert 'if OUT="$(nu-sdlc install --user 2>&1 </dev/tty)"; then' in text
    assert "skipped: the user-wide copy into ~/.claude is a human-only step" in text


def test_piped_without_access_to_the_private_repo_it_clones_the_public_mirror(tmp_path):
    """A new user who cannot read the private repo still gets a checkout (the public mirror)."""
    target = tmp_path / "fresh"
    fake = tmp_path / "bin"
    fake.mkdir()
    real_git = shutil.which("git")
    (fake / "git").write_text("#!/bin/sh\n[ \"$1\" = ls-remote ] && exit 128\nexec " + real_git + " \"$@\"\n")
    (fake / "git").chmod(0o755)
    r = run(["--dry-run", "--dir", str(target)], tmp_path, stdin_script=True,
            env_extra={"PATH": f"{fake}:{os.environ['PATH']}"})
    assert ("would run: git clone --quiet --branch main https://github.com/Fayaz-Deen/nu-sdlc-public.git "
            f"{target}") in r.stdout


def test_piped_with_access_to_the_private_repo_it_clones_the_private_repo(tmp_path):
    target = tmp_path / "fresh"
    fake = tmp_path / "bin"
    fake.mkdir()
    real_git = shutil.which("git")
    (fake / "git").write_text("#!/bin/sh\n[ \"$1\" = ls-remote ] && exit 0\nexec " + real_git + " \"$@\"\n")
    (fake / "git").chmod(0o755)
    r = run(["--dry-run", "--dir", str(target)], tmp_path, stdin_script=True,
            env_extra={"PATH": f"{fake}:{os.environ['PATH']}"})
    assert f"would run: git clone --quiet --branch main https://github.com/Fayaz-Deen/nu-sdlc.git {target}" in r.stdout
