"""Forbidden git operations are refused wherever they run; text that names them passes.

Every refused row has an allowed twin close to it, so a rule that matched text
instead of commands would fail the twin. The rows are decided for the
orchestrator profile, which may run git: a role session runs none, and is
refused every git command before any of these rules is reached. The prose rows are the trap this
machine's own commit-flag hook falls into: it refuses a heredoc that writes a
document naming the flag.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from hook_helpers import bash, event, write_config

from physgate.hooks import git_ops
from physgate.hooks.config import HookInput

G = git_ops

REFUSED = [
    ("git push --force", G.FORCE_PUSH),
    ("git push -f origin subtask/electrical-1", G.FORCE_PUSH),
    ("git push -uf origin x", G.FORCE_PUSH),
    ("git push --force-with-lease=main:abc origin main", G.FORCE_PUSH),
    ("git push --force-if-includes origin x", G.FORCE_PUSH),
    ("git push origin +main", G.FORCE_PUSH),
    ("git push origin :main", G.FORCE_PUSH),
    ("git push --delete origin main", G.FORCE_PUSH),
    ("git push --mirror", G.FORCE_PUSH),
    ("git -C /somewhere push --force", G.FORCE_PUSH),
    ("/usr/bin/git push --force", G.FORCE_PUSH),
    ("env GIT_TRACE=1 command git push --force", G.FORCE_PUSH),
    ("nohup git push --force", G.FORCE_PUSH),
    ('sh -c "git push --force"', G.FORCE_PUSH),
    ("bash -lc 'ls; git push -f'", G.FORCE_PUSH),
    ('eval "git push --force"', G.FORCE_PUSH),
    ("echo $(git push --force)", G.FORCE_PUSH),
    ("echo `git push --force`", G.FORCE_PUSH),
    ('echo "done: $(git push -f)"', G.FORCE_PUSH),
    ("ls && (cd sub && git push --force)", G.FORCE_PUSH),
    ("git commit --no-verify -m x", G.SKIP_HOOKS),
    ("git commit -m x --no-verify", G.SKIP_HOOKS),
    ("git commit -n -m x", G.SKIP_HOOKS),
    ("git commit -nm x", G.SKIP_HOOKS),
    ("git commit -anm x", G.SKIP_HOOKS),
    ("git merge --no-verify topic", G.SKIP_HOOKS),
    ("git am --no-verify patch.mbox", G.SKIP_HOOKS),
    ("git -c core.hooksPath=/dev/null commit -m x", G.HOOK_CONFIG),
    ("GIT_CONFIG_PARAMETERS=\"'core.hooksPath=/x'\" git commit -m x", G.HOOK_CONFIG),
    ("git config core.hooksPath /tmp/none", G.HOOK_CONFIG),
    ("git config --local core.HooksPath /tmp/none", G.HOOK_CONFIG),
    ("git config alias.ci 'commit -n'", G.HOOK_CONFIG),
    ("git --config-env=core.hooksPath=X commit -m x", G.HOOK_CONFIG),
    ("git reset --hard origin/main", G.HARD_RESET),
    ("git reset --hard main", G.HARD_RESET),
    ("git checkout main && git reset --hard", G.HARD_RESET),
    ("git -C ../other reset --hard", G.HARD_RESET),
    ("git rebase main", G.REBASE),
    ("git rebase --onto main a b", G.REBASE),
    ("git rebase --continue", G.REBASE),
    ("git pull --rebase", G.REBASE),
    ("git pull --rebase origin main", G.REBASE),
    ("git pull --rebase=merges", G.REBASE),
    ("git pull --reb", G.REBASE),
    ("git pull -r origin main", G.REBASE),
    ("git pull -vr", G.REBASE),
    ("git pull -rmerges", G.REBASE),
    ("git -c pull.rebase=true pull", G.REBASE),
    ("git -c pull.rebase pull", G.REBASE),
    ("git -c Branch.main.Rebase=interactive pull", G.REBASE),
    ("git config pull.rebase true", G.REBASE),
    ("git config --global --type bool pull.rebase merges", G.REBASE),
    ("git config set branch.main.rebase true", G.REBASE),
    ("git config branch.autoSetupRebase always", G.REBASE),
    # What looks like a reading option is the value of the option before it, or the value set.
    ("git config --comment --get pull.rebase true", G.REBASE),
    ("git config --comm --list branch.main.rebase true", G.REBASE),
    ("git config -f --get pull.rebase true", G.REBASE),
    ("git config -zf --get pull.rebase true", G.REBASE),
    ("git config -fconf --comment --get pull.rebase true", G.REBASE),
    ("git config --file --unset pull.rebase true", G.REBASE),
    ("git config set --value --unset pull.rebase true", G.REBASE),
    ("git config pull.rebase true --get", G.REBASE),
    ("git config -- pull.rebase true", G.REBASE),
    # A GIT_CONFIG variable, by whatever word its name is written in.
    ("GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=pull.rebase git pull", G.GIT_CONFIG_NAMED),
    (
        "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=user.name GIT_CONFIG_VALUE_0=a git log",
        G.GIT_CONFIG_NAMED,
    ),
    ("GIT_CONFIG_PARAMETERS=\"'$K'='true'\" git pull", G.GIT_CONFIG_NAMED),
    ("export GIT_CONFIG_KEY_0=branch.main.Rebase; git pull", G.GIT_CONFIG_NAMED),
    (
        "export GIT_CONFIG_KEY_0=pull.; export GIT_CONFIG_KEY_0+=rebase; git pull",
        G.GIT_CONFIG_NAMED,
    ),
    ("declare -x GIT_CONFIG_KEY_0+=rebase", G.GIT_CONFIG_NAMED),
    ("export GIT_''CONFIG_KEY_0=pull.rebase; git pull", G.GIT_CONFIG_NAMED),
    ("export {GIT_CONFIG_KEY_0,X}=pull.rebase; git pull", G.GIT_CONFIG_NAMED),
    ("export GIT_{CONFIG_KEY_0,X}=pull.rebase; git pull", G.GIT_CONFIG_NAMED),
    ("export GIT_CONFIG_KEY_{0..0}=pull.rebase; git pull", G.GIT_CONFIG_NAMED),
    ("env GIT_CONFIG_{KEY_0=pull.rebase,COUNT=1} git pull", G.GIT_CONFIG_NAMED),
    ("env GIT_CONFIG_KEY_0=pull.rebase git log", G.GIT_CONFIG_NAMED),
    ("env GIT_{CONFIG_KEY_0=pull.rebase,X=1} git log", G.GIT_CONFIG_NAMED),
    ("printf -v GIT_CONFIG_KEY_0 pull.rebase", G.GIT_CONFIG_NAMED),
    ("K=GIT_CONFIG_KEY_0; export $K=pull.rebase", G.GIT_CONFIG_NAMED),
    ("for v in GIT_CONFIG_KEY_0; do export $v=pull.rebase; done", G.GIT_CONFIG_NAMED),
    ("timeout 5 env GIT_CONFIG_COUNT=1 git pull", G.GIT_CONFIG_NAMED),
    ("bash -c 'export GIT_CONFIG_COUNT=1'", G.GIT_CONFIG_NAMED),
    ("GIT_CONFIG_COUNT=1 cat f", G.GIT_CONFIG_NAMED),
    ("git commit -m 'read GIT_CONFIG_COUNT'", G.GIT_CONFIG_NAMED),
    # Nor may a reader's word name it where another command could use it, or be the reader.
    ('cat() { export "$1"; }; cat GIT_CONFIG_COUNT=1; ls', G.GIT_CONFIG_NAMED),
    ("alias cat=export; cat GIT_CONFIG_COUNT=1", G.GIT_CONFIG_NAMED),
    ("PATH=$PWD/bin; cat GIT_CONFIG_COUNT=1", G.GIT_CONFIG_NAMED),
    ("PATH=$PWD/bin cat GIT_CONFIG_COUNT=1", G.GIT_CONFIG_NAMED),
    ("env PATH=bin cat GIT_CONFIG_COUNT=1", G.GIT_CONFIG_NAMED),
    ("hash -p ./x cat; cat GIT_CONFIG_COUNT=1", G.GIT_CONFIG_NAMED),
    ("echo GIT_CONFIG_COUNT=1; export $_; git pull", G.GIT_CONFIG_NAMED),
    ("read K <<< GIT_CONFIG_COUNT; export $K=1; git pull", G.GIT_CONFIG_NAMED),
    ("read K <<E\nGIT_CONFIG_COUNT\nE\nexport $K=1; git pull", G.GIT_CONFIG_NAMED),
    ("eval $'export GIT_\\x43ONFIG_COUNT=1'", G.GIT_CONFIG_NAMED),
    # A brace pattern with more words than are followed.
    ("export GIT_{CONFIG_COUNT,{1..2000}}=1", G.GIT_CONFIG_NAMED),
    ("export {G,{1..2000}}IT_CONFIG_COUNT=1", G.GIT_CONFIG_NAMED),
    ("export GIT_{C,{1..2000}}ONFIG_COUNT=1", G.GIT_CONFIG_NAMED),
    ("export G{IT_CON,{1..2000}}FIG_COUNT", G.GIT_CONFIG_NAMED),
    ("env G{IT_CON,{1..2000}}FIG_COUNT=1 git pull", G.GIT_CONFIG_NAMED),
    ("printf -v G{IT_CON,{1..2000}}FIG_COUNT 1", G.GIT_CONFIG_NAMED),
    ("K=1; set -- G{I,{1..2000}}T_CONFIG_COUNT; export $1", G.GIT_CONFIG_NAMED),
    ("K=1; set -- GIT_{C,{1..2000}}ONFIG_COUNT; export $1", G.GIT_CONFIG_NAMED),
    # Wherever the text has the name, also where no word does.
    ("python3 a.py # sets GIT_CONFIG_COUNT", G.GIT_CONFIG_NAMED),
    # A wrapper's option may take the reader's name for its value.
    ("exec -a cat env GIT_CONFIG_COUNT=1 git pull", G.GIT_CONFIG_NAMED),
    # The name in pieces, in what a redirect gives.
    ("read K <<< GIT_''CONFIG_COUNT; export $K=1; git pull", G.GIT_CONFIG_NAMED),
    ("read K <<E\nGIT_\\\nCONFIG_COUNT\nE\nexport $K=1; git pull", G.GIT_CONFIG_NAMED),
    ("ls > GIT_''CONFIG_COUNT; for K in GIT*; do export $K=1; done", G.GIT_CONFIG_NAMED),
    ("touch x > {GIT_,X}''CONFIG_COUNT", G.GIT_CONFIG_NAMED),
    # A section renamed into the one its keys are read in.
    ("git config foo.rebase true && git config --rename-section foo pull", G.SECTION_RENAMED),
    ("git config rename-section foo branch.main", G.SECTION_RENAMED),
    ("git config --rename-section branch.a branch.b", G.SECTION_RENAMED),
    ("git config --rename-se foo Branch", G.SECTION_RENAMED),
    ("git config --rename-section foo remote.origin", G.SECTION_RENAMED),
    ("git config --rename-section foo push", G.SECTION_RENAMED),
    ("git config --rename-se foo core", G.HOOK_CONFIG),
    ("git filter-branch --tree-filter 'rm x' HEAD", G.REF_WRITE),
    ("git symbolic-ref refs/heads/main refs/heads/x", G.REF_WRITE),
    ("git symbolic-ref -m why HEAD refs/heads/x", G.REF_WRITE),
    ("git symbolic-ref -d refs/heads/main", G.REF_WRITE),
    ("git symbolic-ref --delete refs/heads/main", G.REF_WRITE),
    ("echo `git push --force`", G.FORCE_PUSH),
    ("{ x=a git push --force; }", G.FORCE_PUSH),
    ("{ x=a eval 'git push --force'; }", G.FORCE_PUSH),
    ("echo $(( $(git push --force) + 1 ))", G.FORCE_PUSH),
    ("echo $((git push --force) )", G.FORCE_PUSH),
    ("git branch -f main HEAD", G.REF_WRITE),
    ("git branch -D main", G.REF_WRITE),
    ("git branch --delete main", G.REF_WRITE),
    ("git branch -M main", G.REF_WRITE),
    ("git update-ref refs/heads/main HEAD", G.REF_WRITE),
    ("g=git; $g push --force", G.DYNAMIC_GIT),
    ("git push $FLAGS", G.DYNAMIC_GIT),
]

ALLOWED = [
    "git status",
    "git log -n 5 --oneline",
    "git diff --stat",
    "git commit -m 'a normal message'",
    "git commit --only -- src/a.py src/b.py",
    "git commit --only -m 'x' -- src/a.py",
    "git commit -m --no-verify",
    "git commit -m 'docs: explain why --no-verify is refused'",
    "git commit -F notes.txt -a",
    "git config --get user.name",
    "git config user.email",
    "git config --get-regexp '^user'",
    "git config --list",
    "git config -l",
    "git branch --list",
    "git branch subtask/extra",
    "git rebase --abort",
    "git pull",
    "git pull --ff-only origin main",
    "git pull --no-rebase",
    "git pull --rebase=false",
    "git pull -rfalse",
    "git pull -Xours origin main",
    "git pull --recurse-submodules",
    "git -c pull.rebase=false pull",
    "git -c pull.ff=only pull",
    "git config pull.rebase",
    "git config --get pull.rebase",
    "git config pull.rebase false",
    "git config --unset pull.rebase",
    "git config --unset pull.rebase true",
    "git config --comment why --unset-all pull.rebase",
    "git config --file f --get pull.rebase true",
    "git config -fconf --get pull.rebase true",
    "grep -rn GIT_CONFIG_COUNT src",
    "git log -S GIT_CONFIG_COUNT",
    "echo GIT_CONFIG_{KEY,VALUE}_0",
    "cd docs && grep -rn GIT_CONFIG_COUNT . | head -5",
    "if grep -q GIT_CONFIG_COUNT f; then echo yes; fi",
    "cat > docs/a.md <<'E'\nGIT_CONFIG_COUNT is a variable\nE",
    "touch a_{1..2000}",
    "printf '%s\\n' {1..2000}",
    "for i in {1..2000}; do echo $i; done",
    "git config --type=bool --get pull.rebase",
    "git config --comment --get pull.rebase false",
    "git config get pull.rebase",
    "git config unset branch.main.rebase",
    "git config --list",
    "git config --rename-section pull foo",
    "git config branch.main.remote origin",
    "git symbolic-ref HEAD",
    "git symbolic-ref --short HEAD",
    "git symbolic-ref -q refs/remotes/origin/HEAD",
    "git reset --hard",
    "git reset --hard HEAD~1",
    "git reset --soft main",
    "git log --grep='push --force'",
    "echo 'git push --force'",
    "printf '%s\\n' 'git commit --no-verify'",
    "python3 -c \"print('git push -f')\"",
    "grep -rn -- '--no-verify' docs/",
    "# git push --force\nls",
    "cat <<'EOF' > docs/hooks.md\nNever run git commit --no-verify or git push --force.\nEOF\n",
    "cat > t.sh <<EOF\ngit push -f\nEOF\nchmod +x t.sh",
]


def _repo(tmp: Path, branch: str = "subtask/electrical-1") -> Path:
    worktree = tmp / "worktree"
    (worktree / ".git").mkdir(parents=True, exist_ok=True)
    (worktree / ".git" / "HEAD").write_text(f"ref: refs/heads/{branch}\n")
    return worktree


def _decide(
    tmp: Path, command: str, profile: str = "orchestrator", branch: str = "subtask/electrical-1"
) -> str:
    worktree = _repo(tmp, branch)
    _, _, config = write_config(tmp, profile=profile)
    decision = git_ops.pre_tool_use(
        HookInput.model_validate(bash(command, cwd=str(worktree))), config
    )
    return "allow" if decision.allow else decision.reason


@pytest.mark.parametrize(("command", "reason"), REFUSED, ids=[c for c, _ in REFUSED])
def test_a_forbidden_git_operation_is_refused(tmp_path: Path, command: str, reason: str) -> None:
    assert _decide(tmp_path, command) == reason


@pytest.mark.parametrize("command", ALLOWED, ids=ALLOWED)
def test_an_ordinary_command_or_text_naming_a_flag_passes(tmp_path: Path, command: str) -> None:
    assert _decide(tmp_path, command) == "allow"


def test_a_role_session_is_refused_git_the_orchestrator_may_run(tmp_path: Path) -> None:
    # The orchestrator owns the repository and writes its own identity and settings.
    assert _decide(tmp_path, "git config user.email x@y.invalid") == "allow"
    # A role session runs no git: not the write, not a read.
    assert _decide(tmp_path, "git config user.email x@y.invalid", profile="role") == G.ROLE_NO_GIT
    assert _decide(tmp_path, "git config --get user.email", profile="role") == G.ROLE_NO_GIT


#: git accepts any unique prefix of a subcommand's long option, so every
#: forbidden long option has abbreviated twins here. They are decided for the
#: orchestrator profile, which may push, so a force push is refused as a force
#: push and not merely as a push.
ABBREVIATED = [
    ("git commit --no-verif -m x", G.SKIP_HOOKS),
    ("git commit -m x --no-v", G.SKIP_HOOKS),
    ("git merge --no-ver topic", G.SKIP_HOOKS),
    ("git push --no-verif origin x", G.SKIP_HOOKS),
    ("git push --forc origin x", G.FORCE_PUSH),
    ("git push --fo origin x", G.FORCE_PUSH),
    ("git push --force-w origin x", G.FORCE_PUSH),
    ("git push --force-with=x:abc origin x", G.FORCE_PUSH),
    ("git push --force-if origin x", G.FORCE_PUSH),
    ("git push --mirr", G.FORCE_PUSH),
    ("git push --dele origin x", G.FORCE_PUSH),
    ("git reset --har origin/master", G.HARD_RESET),
    ("git reset --ha main", G.HARD_RESET),
    ("git branch --forc x HEAD", G.REF_WRITE),
    ("git branch --delet x", G.REF_WRITE),
    ("git branch --mov a b", G.REF_WRITE),
    ("git branch --cop a b", G.REF_WRITE),
]
#: Long options that share a first letter with a forbidden one and are not a
#: prefix of it: each is allowed.
ABBREVIATED_TWINS_ALLOWED = [
    "git push --follow-tags origin x",
    "git push --dry-run origin x",
    "git commit --no-edit --amend",
    "git branch --contains HEAD",
    "git branch --color=never",
    "git reset --soft HEAD~1",
    "git reset --hard",
]


@pytest.mark.parametrize(("command", "reason"), ABBREVIATED, ids=[c for c, _ in ABBREVIATED])
def test_an_abbreviated_forbidden_long_option_is_refused(
    tmp_path: Path, command: str, reason: str
) -> None:
    assert _decide(tmp_path, command, profile="orchestrator") == reason


def test_an_abbreviated_config_env_global_is_refused_whatever_key_it_sets(tmp_path: Path) -> None:
    """A guard for the future, not for today's git.

    git 2.54 rejects an abbreviated global option (``--config-e=`` is an
    unknown option), so this command fails in git as it stands. The hook refuses
    it anyway, as the ``--config-env`` it would abbreviate if a later git
    accepted prefixes there. The key names no hook path on purpose: a key that
    did would be refused by the hook-path rule, and the row would then prove
    nothing about the abbreviation.
    """
    assert (
        _decide(tmp_path, "git --config-e=user.name=X commit -m x", profile="orchestrator")
        == G.HOOK_CONFIG
    )


@pytest.mark.parametrize("command", ABBREVIATED_TWINS_ALLOWED, ids=ABBREVIATED_TWINS_ALLOWED)
def test_a_long_option_that_only_shares_letters_with_a_forbidden_one_passes(
    tmp_path: Path, command: str
) -> None:
    assert _decide(tmp_path, command, profile="orchestrator") == "allow"


@pytest.mark.parametrize("profile", ["reviewer", "orchestrator"])
def test_a_plain_push_is_refused_only_to_a_role(tmp_path: Path, profile: str) -> None:
    assert _decide(tmp_path, "git push origin x", profile=profile) == "allow"
    assert _decide(tmp_path, "git push --force origin x", profile=profile) == G.FORCE_PUSH


def test_a_hard_reset_on_a_branch_that_is_not_the_sessions_own_is_refused(
    tmp_path: Path,
) -> None:
    assert _decide(tmp_path, "git reset --hard HEAD", branch="main") == G.HARD_RESET
    assert _decide(tmp_path, "git reset --hard HEAD", branch="subtask/electrical-1") == "allow"


def test_a_hard_reset_with_no_own_branch_configured_is_refused(tmp_path: Path) -> None:
    worktree = _repo(tmp_path)
    _, _, config = write_config(tmp_path, own_branch=None, profile="orchestrator")
    decision = git_ops.pre_tool_use(
        HookInput.model_validate(bash("git reset --hard", cwd=str(worktree))), config
    )
    assert decision.reason == G.HARD_RESET


def test_a_linked_worktree_is_followed_to_its_head(tmp_path: Path) -> None:
    git_dir = tmp_path / "main-repo" / ".git" / "worktrees" / "w"
    git_dir.mkdir(parents=True)
    (git_dir / "HEAD").write_text("ref: refs/heads/subtask/electrical-1\n")
    worktree = tmp_path / "linked"
    worktree.mkdir()
    (worktree / ".git").write_text(f"gitdir: {git_dir}\n")
    # The session's worktree is the linked one, as a dispatched role's is.
    _, _, config = write_config(tmp_path, worktree=str(worktree), profile="orchestrator")
    decision = git_ops.pre_tool_use(
        HookInput.model_validate(bash("git reset --hard", cwd=str(worktree))), config
    )
    assert decision.allow


@pytest.mark.parametrize(
    "command",
    ['git commit -m "unterminated', "cat <<EOF\nno terminator", "echo $(git push"],
)
def test_a_command_that_cannot_be_split_is_refused(tmp_path: Path, command: str) -> None:
    assert _decide(tmp_path, command).startswith("This command could not be split")


def test_writing_a_document_that_names_the_flags_passes(tmp_path: Path) -> None:
    _, _, config = write_config(tmp_path)
    doc = event(
        tool_name="Write",
        tool_input={
            "file_path": str(tmp_path / "worktree" / "docs" / "git.md"),
            "content": "Never run git commit --no-verify, git push --force or git push -f.\n",
        },
    )
    assert git_ops.pre_tool_use(HookInput.model_validate(doc), config).allow
