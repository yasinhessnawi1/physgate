//! Starting and resuming a run from the menu bar.
//!
//! The shell runs the harness's own entry point on a run, as a person would in a terminal,
//! and nothing a page says takes part: no command here can be called from any page, and the
//! operator server still starts nothing. Every argument comes from the run's own records or
//! from a folder the person picked in a native dialog:
//!
//! - the run folder is a real folder (never a link) in a folder the app serves, holding the
//!   run's configuration and its event log, each a real file;
//! - the hooks folder is the one the run's last installation check recorded, and the review
//!   folder the one the run recorded;
//! - the target repository is picked once per run, must hold the commit the run was made on, and
//!   must be the one the run's own worktree belongs to;
//! - the checkout is the worktree at the commit the run recorded, clean, with its environment.
//!
//! The records are read as untrusted text: every value is held to its shape before it reaches
//! a dialog or a command line. Only a run on a Claude subscription is started here. The
//! credential is read from the Keychain at the start and put in that one child's environment,
//! with both credential variables first removed from what the child inherits. The child gets
//! a process group of its own, no standard input, and an owner-only log outside the run's
//! folder; quitting the app leaves it going.

use std::collections::{HashMap, HashSet};
use std::ffi::{OsStr, OsString};
use std::fs::{self, File, OpenOptions};
use std::io::{self, BufRead, BufReader, Read, Seek, SeekFrom};
use std::os::unix::fs::{OpenOptionsExt, PermissionsExt};
use std::os::unix::io::AsRawFd;
use std::os::unix::process::{CommandExt, ExitStatusExt};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, ExitStatus, Stdio};
use std::sync::{mpsc, Mutex, MutexGuard, OnceLock};
use std::thread;
use std::time::{Duration, SystemTime};

use serde::Deserialize;

use crate::commands::{plain, without_commands};
use crate::keychain::{Secret, Unread};
use crate::printable::one_line;
use crate::run_arguments::{self, Places, Verb};
use crate::runs::shown;

/// The run's configuration, in its folder.
const RUN_CONFIG: &str = "run.json";
/// The run's event log, in its folder.
const EVENTS: &str = "events.jsonl";
/// The run's record of where its reviews are prepared, in its folder.
const REVIEW_ROOT: &str = "review_root.json";
/// The credential mode the app starts runs in.
const SUBSCRIPTION: &str = "subscription";
/// The event every driving command records before it starts anything.
const DRIVEN_EVENT: &str = "os_layer_checked";
/// The event that records the hooks folder a command ran under.
const INSTALL_EVENT: &str = "install_checked";
/// The run's own worktree on its branch, in its folder: a worktree of its target repository.
const INTEGRATION: &str = "worktrees/_integration";
/// The most of one value of a refusal a dialog shows; the log has the rest.
const LONGEST_VALUE: usize = 600;
/// The most values of a refusal a dialog shows.
const MOST_VALUES: usize = 12;
/// How long the harness is given to say where a run's log ends.
const NEXT_STEP_LIMIT: Duration = Duration::from_secs(15);
/// What the harness of a run's own checkout is asked: the step its log leaves the run at. It
/// reads the log and writes nothing.
const NEXT_STEP_ASKED: &str = "import sys\n\
    from pathlib import Path\n\
    from physgate.orchestrator.events import read_events\n\
    from physgate.orchestrator.replay import replay\n\
    print(replay(read_events(Path(sys.argv[1]))).next_step().kind)\n";
/// The most a configuration or a review-folder record may hold.
const LARGEST_RECORD: u64 = 4 * 1024 * 1024;
/// How much of the end of a run's log is read for its refusal.
const LOG_TAIL: u64 = 256 * 1024;
/// The most runs the menu offers, newest first.
const MOST_OFFERED: usize = 20;
/// The most folders looked at in one served folder.
const MOST_LISTED: usize = 500;
/// The login shell asked for the user's `PATH`.
const LOGIN_SHELL: &str = "/bin/zsh";
/// What the login shell is asked: its `PATH`, between a line that begins the answer, after
/// anything its profile prints, and a line that ends it; nothing else of its environment.
const PATH_ASKED: &str =
    "printf '\\n%s\\n%s\\n%s\\n' physgate-path-start \"$PATH\" physgate-path-end";
/// The line that begins the login shell's answer: whatever it prints before it is not read.
const PATH_START: &str = "physgate-path-start";
/// The line that ends the login shell's answer: whatever it prints after it is not read.
const PATH_END: &str = "physgate-path-end";
/// The longest `PATH` taken from the login shell.
const LONGEST_PATH: usize = 64 * 1024;
/// How long the login shell is given to answer; past it, runs get the app's own `PATH`.
pub const LOGIN_PATH_LIMIT: Duration = Duration::from_secs(5);
/// The commit from which `run` and `resume` refuse, themselves, a second command driving the
/// same run. A run recorded before it is driven on code that does not, so the app cannot keep
/// a terminal command from driving it beside the app's own.
pub const ONE_DRIVER_SINCE: &str = "c9c0858dca00e9364fc15ef848cd219a43e6ff55";

/// The variables a run reads a credential from: neither is inherited by any child started here,
/// as neither is by the operator server.
fn credential_variables() -> [&'static str; 2] {
    crate::server::secret_variables()
}

/// `command` without either credential variable in what it inherits.
fn without_credentials(command: &mut Command) -> &mut Command {
    for name in credential_variables() {
        command.env_remove(name);
    }
    command
}

/// The credential a run in `auth` mode is started with here, if the app starts such runs.
fn secret_for(auth: &str) -> Option<Secret> {
    (auth == SUBSCRIPTION).then_some(Secret::SubscriptionToken)
}

/// Whether `text` is a full commit id: forty lowercase hexadecimal digits.
fn is_commit(text: &str) -> bool {
    text.len() == 40
        && text
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

/// Whether `text` has the shape the harness gives a run's id.
fn is_run_id(text: &str) -> bool {
    (1..=64).contains(&text.len())
        && text
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
}

/// Whether `text` has the shape the harness gives an account's name.
fn is_account(text: &str) -> bool {
    (1..=64).contains(&text.len())
        && text.starts_with(|c: char| c.is_ascii_alphanumeric())
        && text
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-' || b == b'.')
}

/// Whether `c` could break a line of a dialog, hide itself, or turn the text around it: a
/// control character, any white space but the plain space, a zero-width character, or a
/// mark that sets the direction of text.
fn hides_or_breaks(c: char) -> bool {
    c.is_control()
        || (c.is_whitespace() && c != ' ')
        || matches!(
            c,
            '\u{200B}'..='\u{200F}' | '\u{202A}'..='\u{202E}' | '\u{2060}'..='\u{2069}' | '\u{FEFF}'
        )
}

/// Whether `path` can be named on a command line and in a dialog exactly as it is: absolute,
/// readable as text, and with nothing in it that could break, hide or turn a line around.
fn is_plain_place(path: &Path) -> bool {
    path.is_absolute()
        && path
            .to_str()
            .is_some_and(|text| !text.chars().any(hides_or_breaks))
}

/// Refuse `path` unless it is a folder itself, not a link to one.
fn real_folder(path: &Path) -> Result<(), String> {
    match fs::symlink_metadata(path) {
        Ok(meta) if meta.file_type().is_symlink() => Err(format!(
            "{} is a link. The app follows no link to a run.",
            shown(path)
        )),
        Ok(meta) if meta.is_dir() => Ok(()),
        Ok(_) => Err(format!("{} is not a folder.", shown(path))),
        Err(e) => Err(format!("{} could not be read: {e}", shown(path))),
    }
}

/// Open `path` only if it is a file itself: the open refuses a link, and anything that is
/// not a regular file is refused after it.
fn open_file(path: &Path) -> Result<File, String> {
    let file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(path)
        .map_err(|e| {
            if e.raw_os_error() == Some(libc::ELOOP) {
                format!(
                    "{} is a link. The app follows no link to a run's records.",
                    shown(path)
                )
            } else {
                format!("{} could not be opened: {e}", shown(path))
            }
        })?;
    if file.metadata().is_ok_and(|meta| meta.is_file()) {
        Ok(file)
    } else {
        Err(format!("{} is not a file.", shown(path)))
    }
}

/// The text of a small record.
fn read_record(path: &Path) -> Result<String, String> {
    let mut text = String::new();
    open_file(path)?
        .take(LARGEST_RECORD + 1)
        .read_to_string(&mut text)
        .map_err(|e| format!("{} could not be read: {e}", shown(path)))?;
    if u64::try_from(text.len()).map_or(true, |size| size > LARGEST_RECORD) {
        return Err(format!(
            "{} is too large to be a run's record.",
            shown(path)
        ));
    }
    Ok(text)
}

#[derive(Deserialize)]
struct RunConfig {
    run_id: String,
    auth: String,
    target_head: String,
    harness: Harness,
    #[serde(default)]
    account: Option<Account>,
}

#[derive(Deserialize)]
struct Harness {
    commit: Option<String>,
    clean: bool,
}

#[derive(Deserialize)]
struct Account {
    name: String,
}

#[derive(Deserialize)]
struct ReviewRoot {
    review_root: String,
}

#[derive(Deserialize)]
struct EventLine {
    kind: String,
    #[serde(default)]
    path: Option<serde_json::Value>,
}

fn run_config(run_dir: &Path) -> Result<RunConfig, String> {
    let path = run_dir.join(RUN_CONFIG);
    serde_json::from_str(&read_record(&path)?)
        .map_err(|_| format!("{} does not read as a run's configuration.", shown(&path)))
}

/// What the app needs of a run's records to start it, each value held to its shape.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Records {
    /// The run's folder: absolute, a real folder.
    pub run_dir: PathBuf,
    pub run_id: String,
    /// The commit of the harness the run was recorded on.
    pub commit: String,
    /// The target repository's commit the run was made on.
    pub target_head: String,
    /// The name of the account the run draws on.
    pub account: String,
    /// The credential its mode names.
    pub secret: Secret,
    /// Whether a command has driven it before.
    pub verb: Verb,
    /// The hooks folder its last installation check recorded.
    pub install: PathBuf,
    /// The folder its reviews are prepared in, as it recorded it.
    pub review_root: PathBuf,
}

/// What the event log says: whether a command drove the run, and the hooks folder last checked.
fn events(path: &Path) -> Result<(bool, Option<PathBuf>), String> {
    let reader = BufReader::new(open_file(path)?);
    let mut driven = false;
    let mut install = None;
    for line in reader.split(b'\n') {
        let line = line.map_err(|e| format!("{} could not be read: {e}", shown(path)))?;
        // A line in another shape is the harness's to judge, when it reads its own log.
        let Ok(event) = serde_json::from_slice::<EventLine>(&line) else {
            continue;
        };
        if event.kind == DRIVEN_EVENT {
            driven = true;
        } else if event.kind == INSTALL_EVENT {
            if let Some(serde_json::Value::String(place)) = event.path {
                install = Some(PathBuf::from(place));
            }
        }
    }
    Ok((driven, install))
}

fn review_root(run_dir: &Path) -> Result<PathBuf, String> {
    let path = run_dir.join(REVIEW_ROOT);
    if fs::symlink_metadata(&path).is_err() {
        return Err(
            "This run has not recorded where its reviews are prepared, so the app cannot \
             name that folder for it. Its first start is made from Terminal; the app can \
             resume it afterwards."
                .into(),
        );
    }
    let record: ReviewRoot = serde_json::from_str(&read_record(&path)?)
        .map_err(|_| format!("{} does not read as the run's record.", shown(&path)))?;
    Ok(PathBuf::from(record.review_root))
}

/// The records of the run in `run_dir`, or why the app does not start it.
pub fn records(run_dir: &Path) -> Result<Records, String> {
    if !is_plain_place(run_dir) {
        return Err("The run's folder has a name the app does not pass on.".into());
    }
    real_folder(run_dir)?;
    let config = run_config(run_dir)?;
    if !is_run_id(&config.run_id) {
        return Err("The run's configuration names it in a shape no run has.".into());
    }
    let Some(secret) = secret_for(&config.auth) else {
        return Err(
            "This run does not draw on a Claude subscription. The app starts only runs that \
             do; any other run is resumed from Terminal."
                .into(),
        );
    };
    let commit = config
        .harness
        .commit
        .filter(|commit| config.harness.clean && is_commit(commit))
        .ok_or_else(|| {
            "This run was not recorded on a clean commit of the harness, so no checkout can \
             be matched to it. It is resumed from Terminal."
                .to_string()
        })?;
    if !is_commit(&config.target_head) {
        return Err("The run's configuration names no commit of its target repository.".into());
    }
    let account = config
        .account
        .map(|account| account.name)
        .filter(|name| is_account(name))
        .ok_or_else(|| {
            "This run names no account, so the app cannot say which one it would draw on. \
             It is resumed from Terminal."
                .to_string()
        })?;
    let (driven, install) = events(&run_dir.join(EVENTS))?;
    let install = install.ok_or_else(|| {
        "This run has not recorded a hooks folder yet, so the app cannot name one for it. \
         Its first start is made from Terminal; the app can resume it afterwards."
            .to_string()
    })?;
    let review_root = review_root(run_dir)?;
    if !is_plain_place(&install) || !is_plain_place(&review_root) {
        return Err("The run's records name a folder the app does not pass on.".into());
    }
    Ok(Records {
        run_dir: run_dir.to_path_buf(),
        run_id: config.run_id,
        commit,
        target_head: config.target_head,
        account,
        secret,
        verb: if driven { Verb::Resume } else { Verb::Run },
        install,
        review_root,
    })
}

/// A run the menu offers.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Candidate {
    /// The run's folder, with every link on the way to it resolved.
    pub run_dir: PathBuf,
    pub run_id: String,
}

/// `folder` as a candidate, with when its event log last changed: a real folder holding a
/// subscription run's configuration and an event log, both real files.
fn candidate(folder: &Path) -> Option<(SystemTime, Candidate)> {
    real_folder(folder).ok()?;
    let config = run_config(folder).ok()?;
    secret_for(&config.auth)?;
    if !is_run_id(&config.run_id) {
        return None;
    }
    let log = fs::symlink_metadata(folder.join(EVENTS)).ok()?;
    if !log.is_file() {
        return None;
    }
    let changed = log.modified().unwrap_or(SystemTime::UNIX_EPOCH);
    let run_dir = fs::canonicalize(folder).ok()?;
    Some((
        changed,
        Candidate {
            run_dir,
            run_id: config.run_id,
        },
    ))
}

/// The runs in the served `folders` the app could start: each folder if it is a run itself,
/// else the runs directly inside it. Newest first, each once, at most [`MOST_OFFERED`].
pub fn candidates(folders: &[PathBuf]) -> Vec<Candidate> {
    let mut found: Vec<(SystemTime, Candidate)> = Vec::new();
    for folder in folders {
        if let Some(run) = candidate(folder) {
            found.push(run);
            continue;
        }
        let Ok(entries) = fs::read_dir(folder) else {
            continue;
        };
        found.extend(
            entries
                .flatten()
                .take(MOST_LISTED)
                .filter_map(|entry| candidate(&entry.path())),
        );
    }
    found.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| a.1.run_id.cmp(&b.1.run_id)));
    let mut seen = HashSet::new();
    found
        .into_iter()
        .map(|(_, run)| run)
        .filter(|run| seen.insert(run.run_dir.clone()))
        .take(MOST_OFFERED)
        .collect()
}

/// Whether a command drives the run in `run_dir` now.
///
/// `run`, `resume` and `decompose` hold the run folder's lock alone for as long as they drive,
/// and other commands hold it shared for a look or a sweep. An exclusive lock is tried without
/// waiting and given back at once: if it cannot be had, the run is driven. A driver that asks
/// for its lock in that instant asks again for a moment before it refuses, so the question
/// never turns a start away; and a driver started between this question and the app's own
/// start is not raced: the harness refuses the second one itself, and the app shows that.
pub fn driven(run_dir: &Path) -> io::Result<bool> {
    let folder = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_DIRECTORY | libc::O_NOFOLLOW)
        .open(run_dir)?;
    // SAFETY: `flock` on a descriptor this function owns and closes.
    let taken = unsafe { libc::flock(folder.as_raw_fd(), libc::LOCK_EX | libc::LOCK_NB) };
    if taken == 0 {
        // SAFETY: as above; the lock is given back before the descriptor is closed.
        unsafe {
            libc::flock(folder.as_raw_fd(), libc::LOCK_UN);
        }
        return Ok(false);
    }
    let refused = io::Error::last_os_error();
    if refused.kind() == io::ErrorKind::WouldBlock {
        Ok(true)
    } else {
        Err(refused)
    }
}

/// What is said of a run that a command drives already.
pub const ALREADY_DRIVEN: &str = "A command is driving this run already, here or in a \
    terminal. A run has one driver at a time, so the app starts no second one.";

/// Refuse a run that is driven, or whose folder's lock cannot be asked.
pub fn require_undriven(run_dir: &Path) -> Result<(), String> {
    match driven(run_dir) {
        Ok(false) => Ok(()),
        Ok(true) => Err(ALREADY_DRIVEN.into()),
        Err(e) => Err(format!(
            "Whether a command drives this run could not be asked ({e}), so the app does not \
             start it."
        )),
    }
}

/// The command that asks the login `shell` for its `PATH`, with neither credential variable.
fn login_shell_command(shell: &Path) -> Command {
    let mut command = Command::new(shell);
    command.args(["-lc", PATH_ASKED]);
    without_credentials(&mut command);
    command
}

/// What the login shell answered when asked for its `PATH`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum LoginPath {
    /// The absolute folders of its `PATH`, in their order, and how many empty or relative
    /// entries were left out of it.
    Found { path: OsString, dropped: usize },
    /// No answer within the limit: runs get the app's own `PATH`.
    TimedOut,
    /// It answered with something no list is taken from: a character in it does not show, it is
    /// too long, or no entry of it is absolute. Runs get the app's own.
    NotUsable,
    /// It failed, or gave none: runs get the app's own.
    NotGiven,
}

/// The absolute entries of `path`, in their order, and how many others were left out: an empty
/// or relative entry means the folder a command happens to run in, so none is handed on. `None`
/// for a list with a character in it that hides or breaks, wherever it stands, for one that is
/// too long, and for one with no absolute entry.
fn absolute_entries(path: &str) -> Option<(String, usize)> {
    if path.len() > LONGEST_PATH || path.chars().any(hides_or_breaks) {
        return None;
    }
    let (kept, left_out): (Vec<&str>, Vec<&str>) =
        path.split(':').partition(|entry| entry.starts_with('/'));
    (!kept.is_empty()).then(|| (kept.join(":"), left_out.len()))
}

/// Ask the login shell `command` for its `PATH`, waiting at most `limit` for the line that
/// ends its answer. The answer is everything between the line that begins it and that one, so
/// a list with a line break in it is seen whole; nothing printed before or later is read, and
/// a job the profile left holding the shell's output cannot make anything wait past `limit`.
fn ask_login_path(mut command: Command, limit: Duration) -> LoginPath {
    let Ok(mut child) = command
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
    else {
        return LoginPath::NotGiven;
    };
    let Some(output) = child.stdout.take() else {
        let _ = child.kill();
        let _ = child.wait();
        return LoginPath::NotGiven;
    };
    let (answer, answered) = mpsc::channel();
    thread::spawn(move || {
        // Split at the line feed alone: a carriage return before one is part of the list.
        let mut list: Option<Vec<Vec<u8>>> = None;
        for line in BufReader::new(output).split(b'\n') {
            let Ok(line) = line else { break };
            match &mut list {
                None if line == PATH_START.as_bytes() => list = Some(Vec::new()),
                None => {}
                Some(lines) if line == PATH_END.as_bytes() => {
                    let _ = answer.send(String::from_utf8(lines.join(&b'\n')).ok());
                    return;
                }
                Some(lines) => lines.push(line),
            }
        }
        let _ = answer.send(None);
    });
    let got = answered.recv_timeout(limit);
    let _ = child.kill();
    let _ = child.wait();
    match got {
        Ok(Some(path)) if !path.is_empty() => {
            absolute_entries(&path).map_or(LoginPath::NotUsable, |(path, dropped)| {
                LoginPath::Found {
                    path: OsString::from(path),
                    dropped,
                }
            })
        }
        Ok(_) => LoginPath::NotGiven,
        Err(_) => LoginPath::TimedOut,
    }
}

/// The user's `PATH` as their login shell sets it. An app opened from the Dock or Finder has
/// only the system's short one, on which the harness finds neither Claude Code nor a recent
/// enough history tool; a run started from the app is given this one instead.
fn login_path() -> LoginPath {
    ask_login_path(
        login_shell_command(Path::new(LOGIN_SHELL)),
        LOGIN_PATH_LIMIT,
    )
}

/// What the history tool says of `folder` for `words`, if it ran and succeeded.
fn history(folder: &Path, words: &[&str]) -> Option<String> {
    let mut command = Command::new("git");
    command
        .arg("-C")
        .arg(folder)
        .args(words)
        .stdin(Stdio::null());
    let out = without_credentials(&mut command).output().ok()?;
    out.status
        .success()
        .then(|| String::from_utf8_lossy(&out.stdout).into_owned())
}

/// The entry point inside a checkout.
fn entry_point(checkout: &Path) -> PathBuf {
    crate::server::entry_point(checkout)
}

/// The checkout among `worktrees` a run recorded on `commit` is driven from: its head is that
/// commit, nothing in it is uncommitted, and it has its environment. Else a refusal naming
/// the commit.
pub fn checkout_for(commit: &str, worktrees: &[PathBuf]) -> Result<PathBuf, String> {
    if !is_commit(commit) {
        return Err("The run names no commit of the harness.".into());
    }
    let mut changed = None;
    let mut bare = None;
    for worktree in worktrees {
        let at_commit =
            history(worktree, &["rev-parse", "HEAD"]).is_some_and(|head| head.trim() == commit);
        if !at_commit {
            continue;
        }
        let clean = history(worktree, &["status", "--porcelain"])
            .is_some_and(|listed| listed.trim().is_empty());
        if clean && entry_point(worktree).is_file() {
            return Ok(worktree.clone());
        }
        if clean {
            bare = Some(worktree);
        } else {
            changed = Some(worktree);
        }
    }
    Err(match (changed, bare) {
        (_, Some(worktree)) => format!(
            "This run was recorded on commit {commit} of the harness. The checkout at that \
             commit, {}, has no environment of its own yet, so the app cannot start the run \
             from it.",
            shown(worktree)
        ),
        (Some(worktree), None) => format!(
            "This run was recorded on commit {commit} of the harness. The checkout at that \
             commit, {}, holds changes that are not committed, and a run is resumed only on \
             the code it recorded.",
            shown(worktree)
        ),
        (None, None) => format!(
            "This run was recorded on commit {commit} of the harness, and no checkout the app \
             knows is at that commit. A run is resumed only on the code it recorded: a \
             worktree at that commit, clean, with its environment."
        ),
    })
}

/// Refuse a run recorded on `commit` unless that commit holds `since` (in production
/// [`ONE_DRIVER_SINCE`]): only code from there on refuses a second driver itself, so only such
/// a run is started from the app. Asked of the history tool in `checkout`.
pub fn require_one_driver(checkout: &Path, commit: &str, since: &str) -> Result<(), String> {
    if !is_commit(commit) || !is_commit(since) {
        return Err("The run names no commit of the harness.".into());
    }
    if history(checkout, &["merge-base", "--is-ancestor", since, commit]).is_some() {
        return Ok(());
    }
    Err(format!(
        "This run was recorded on commit {commit} of the harness, which is older than the \
         harness's own refusal of a second command driving the same run. The app could not \
         keep a command in a terminal from driving it at the same time, so this run is not \
         resumed from the app. Resume it at the terminal."
    ))
}

/// The git directory every worktree of a repository shares, read from the files of `folder`, one
/// of them: its `.git` folder, or, for a linked worktree, the one its `.git` file points into. A
/// relative pointer is read from `folder`, as git and the harness read it. `None` for anything
/// else, a link included.
fn shared_git_dir(folder: &Path) -> Option<PathBuf> {
    let dot = folder.join(".git");
    if fs::symlink_metadata(&dot).ok()?.is_dir() {
        return fs::canonicalize(&dot).ok();
    }
    let text = read_record(&dot).ok()?;
    let named = text.strip_prefix("gitdir:")?.trim();
    if named.is_empty() {
        return None;
    }
    // <shared>/worktrees/<name>; joined, an absolute pointer stays as it is.
    let admin = folder.join(named);
    let worktrees = admin.parent()?;
    (worktrees.file_name()? == "worktrees")
        .then(|| fs::canonicalize(worktrees.parent()?).ok())
        .flatten()
}

/// Refuse `target` unless it is the repository the run in `run_dir` was made in: the one the
/// run's own worktree belongs to. A clone or an older copy holds the run's first commit too, and
/// a run resumed there finds no branch of its own, or an old one, which can halt it for good.
/// A run whose worktree is not there (finished and cleared) is not judged: nothing says whose
/// it is.
fn require_own_target(target: &Path, run_dir: &Path) -> Result<(), String> {
    let worktree = run_dir.join(INTEGRATION);
    if fs::symlink_metadata(&worktree).is_err() {
        return Ok(());
    }
    let Some(own) = shared_git_dir(&worktree) else {
        return Err(format!(
            "The run's own worktree, {}, names no repository that is there, so the app cannot \
             tell which one is the run's. If the repository was moved, move it back.",
            shown(&worktree)
        ));
    };
    if shared_git_dir(target).as_ref() == Some(&own) {
        return Ok(());
    }
    Err(format!(
        "{} is not the repository this run was made in, though it holds the commit the run \
         started from: it is a clone or a copy. The run's own worktree belongs to {}. Choose \
         the run again and pick that one.",
        shown(target),
        shown(own.parent().unwrap_or(&own))
    ))
}

/// Refuse `target` unless it is a real folder whose repository holds the commit the run of
/// `records` was made on, and is the one it was made in.
pub fn require_target(target: &Path, records: &Records) -> Result<(), String> {
    let head = &records.target_head;
    if !is_plain_place(target) || !is_commit(head) {
        return Err("The target repository has a name the app does not pass on.".into());
    }
    real_folder(target)?;
    let commit = format!("{head}^{{commit}}");
    if history(target, &["cat-file", "-e", &commit]).is_none() {
        return Err(format!(
            "{} does not hold commit {head}, which this run was made on, so it is not the \
             run's target repository.",
            shown(target)
        ));
    }
    require_own_target(target, &records.run_dir)
}

/// Whether the log of a run left by a command says it is finished, asked of the harness of
/// `checkout`, the run's own. No answer in time, or any other, says nothing.
pub fn is_finished(checkout: &Path, records: &Records) -> bool {
    if records.verb != Verb::Resume {
        return false;
    }
    let mut command = Command::new(checkout.join(".venv/bin/python"));
    command
        .args(["-I", "-B", "-c", NEXT_STEP_ASKED])
        .arg(records.run_dir.join(EVENTS))
        .current_dir(checkout);
    crate::engine::run_within(without_credentials(&mut command), NEXT_STEP_LIMIT)
        .is_some_and(|step| step.trim() == "done")
}

/// Everything a start is made of.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Plan {
    pub records: Records,
    /// The checkout whose entry point is run.
    pub checkout: PathBuf,
    /// The target repository.
    pub target: PathBuf,
    /// The commit the run's own must hold ([`ONE_DRIVER_SINCE`]).
    pub since: String,
    /// Whether the run's log says it is finished ([`is_finished`]).
    pub finished: bool,
}

impl Plan {
    /// Refuse unless everything the person was shown still holds: the records read the same,
    /// the checkout is still at the commit and clean, the target still holds its commit.
    fn still_holds(&self) -> Result<(), String> {
        if records(&self.records.run_dir)? != self.records {
            return Err(
                "The run's records changed while you were asked, so nothing was started. \
                 Choose the run again to see what it says now."
                    .into(),
            );
        }
        checkout_for(&self.records.commit, std::slice::from_ref(&self.checkout))?;
        require_one_driver(&self.checkout, &self.records.commit, &self.since)?;
        require_target(&self.target, &self.records)
    }

    fn arguments(&self) -> Result<Vec<std::ffi::OsString>, String> {
        run_arguments::arguments(
            self.records.verb,
            &Places {
                run_dir: &self.records.run_dir,
                target: &self.target,
                install: &self.records.install,
                review_root: &self.records.review_root,
            },
        )
        .ok_or_else(|| "The run's records name a folder the app does not pass on.".to_string())
    }
}

/// What the person is asked before a start: the run, the commit and the account by name, and
/// every folder the start is given. Refused if any part of it could not be shown as it is.
pub fn confirmation(plan: &Plan) -> Result<String, String> {
    let records = &plan.records;
    let places = [
        &plan.checkout,
        &plan.target,
        &records.install,
        &records.review_root,
        &records.run_dir,
    ];
    if places.iter().any(|place| !is_plain_place(place)) {
        return Err("The start names a folder the app does not show or pass on.".into());
    }
    let (action, what) = match records.verb {
        Verb::Resume if plan.finished => (
            "Resume",
            "Its log says it is finished. A resume takes a decision made since then; with none, \
             it only adds lines to that log.",
        ),
        Verb::Resume => ("Resume", "It is taken over where its last command left it."),
        Verb::Run => ("Start", "No command has driven it yet."),
    };
    let text = format!(
        "{action} run {id}? {what}\n\n\
         Commit: {commit}\n\
         Account: {account}\n\
         Checkout: {checkout}\n\
         Target repository: {target}\n\
         Hooks folder: {install}\n\
         Review folder: {review}\n\
         Run folder: {run}\n\n\
         The account's token is read from the Keychain for this one start. The run then goes \
         on by itself, also after the app quits.",
        id = records.run_id,
        commit = records.commit,
        account = records.account,
        checkout = shown(&plan.checkout),
        target = shown(&plan.target),
        install = shown(&records.install),
        review = shown(&records.review_root),
        run = shown(&records.run_dir),
    );
    if plain(&text) == text {
        Ok(text)
    } else {
        Err(
            "What this start would do cannot be shown in full, because a name in the run's \
             records reads as something else. Nothing is started that cannot be shown."
                .into(),
        )
    }
}

/// What the person is asked before a run the app started is told to stop.
pub fn stop_confirmation(started: &Started) -> String {
    plain(&format!(
        "Stop run {id}?\n\n\
         Commit: {commit}\n\
         Account: {account}\n\
         Run folder: {run}\n\n\
         The run is asked to stop: it ends its sessions, removes their credentials and \
         leaves its records as they are. It can be resumed afterwards.",
        id = started.run_id,
        commit = started.commit,
        account = started.account,
        run = shown(&started.run_dir),
    ))
}

/// A new log for a start of `run_id`, in `folder`: owner-only, never a link, and never inside
/// the run's own folder.
pub fn open_log(
    folder: &Path,
    run_id: &str,
    run_dir: &Path,
    at: u64,
) -> Result<(File, PathBuf), String> {
    if !is_run_id(run_id) {
        return Err("The run is named in a shape no run has.".into());
    }
    if crate::config::within(folder, run_dir) {
        return Err(format!(
            "{} is inside the run's own folder; a run's log is kept outside it.",
            shown(folder)
        ));
    }
    crate::runs::ensure(folder)?;
    fs::set_permissions(folder, fs::Permissions::from_mode(0o700))
        .map_err(|e| format!("{} could not be made private: {e}", shown(folder)))?;
    let path = folder.join(format!("{run_id}.{at}.log"));
    let file = OpenOptions::new()
        .append(true)
        .create_new(true)
        .mode(0o600)
        .custom_flags(libc::O_NOFOLLOW)
        .open(&path)
        .map_err(|e| format!("{} could not be made: {e}", shown(&path)))?;
    file.set_permissions(fs::Permissions::from_mode(0o600))
        .map_err(|e| format!("{} could not be made private: {e}", shown(&path)))?;
    Ok((file, path))
}

/// The command of a start: the checkout's entry point with the plan's arguments, no standard
/// input, both outputs to `log`, a process group of its own, and of the two credential
/// variables only `variable`, set to `value`; `path` as its `PATH` where one is given, else
/// the app's own. Never formatted or logged: it holds the secret.
fn command(
    plan: &Plan,
    variable: &str,
    value: &str,
    log: &File,
    path: Option<&OsStr>,
) -> Result<Command, String> {
    let unusable = |e: io::Error| format!("The run's log could not be used: {e}");
    let mut command = Command::new(entry_point(&plan.checkout));
    command
        .args(plan.arguments()?)
        .current_dir(&plan.checkout)
        .stdin(Stdio::null())
        .stdout(log.try_clone().map_err(unusable)?)
        .stderr(log.try_clone().map_err(unusable)?)
        .process_group(0);
    without_credentials(&mut command).env(variable, value);
    if let Some(path) = path {
        command.env("PATH", path);
    }
    Ok(command)
}

/// A run this launch of the app started.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Started {
    /// The run's folder, as its candidate names it.
    pub run_dir: PathBuf,
    pub run_id: String,
    pub commit: String,
    pub account: String,
    /// What it writes to its standard output and error.
    pub log: PathBuf,
}

struct Running {
    child: Child,
    about: Started,
    stop_asked: bool,
}

/// A run the app started that has ended.
#[derive(Debug)]
pub struct Ended {
    pub about: Started,
    pub status: ExitStatus,
    /// Whether the app itself asked it to stop.
    pub stop_asked: bool,
}

/// What became of a run the app started.
#[derive(Debug)]
pub enum Seen {
    /// It is still going.
    Going,
    /// It has ended, and is held no longer.
    Ended(Ended),
    /// The app holds no such run.
    NotHeld,
}

#[derive(Default)]
struct Runs {
    /// Runs a start is under way for, from the choice in the menu to the spawn.
    starting: HashSet<PathBuf>,
    /// Runs started in this launch and not yet seen to end, each child still unreaped.
    running: HashMap<PathBuf, Running>,
    /// The runs the menu last listed: a menu choice is one of these, or nothing.
    offered: Vec<Candidate>,
    /// The started runs the menu last listed, likewise.
    stoppable: Vec<Started>,
    /// Each run folder's name in the menu for this launch: its place here, given once and
    /// never to another folder, so a choice names the same run however the list is sorted.
    names: Vec<PathBuf>,
}

/// The runs this launch of the app starts, started or stops. One start per run at a time.
#[derive(Default)]
pub struct Steering {
    runs: Mutex<Runs>,
    /// The `PATH` runs are started with, asked of the login shell once per launch.
    path: OnceLock<LoginPath>,
}

/// One start of one run under way: while it lives, no other start of that run begins.
pub struct Claim<'a> {
    steering: &'a Steering,
    run_dir: PathBuf,
}

impl Drop for Claim<'_> {
    fn drop(&mut self) {
        self.steering.runs().starting.remove(&self.run_dir);
    }
}

impl Steering {
    fn runs(&self) -> MutexGuard<'_, Runs> {
        self.runs
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
    }

    /// Steering whose runs are started with `path` (`None`: the app's own), never asking the
    /// login shell.
    #[cfg(test)]
    pub fn with_path(path: Option<OsString>) -> Self {
        let steering = Self::default();
        let asked = path.map_or(LoginPath::NotGiven, |path| LoginPath::Found {
            path,
            dropped: 0,
        });
        steering
            .path
            .set(asked)
            .expect("a new steering has no path yet");
        steering
    }

    /// What the login shell answered, asked once per launch.
    pub fn login_path(&self) -> &LoginPath {
        self.path.get_or_init(login_path)
    }

    /// The `PATH` runs started here get: the login shell's; `None` if it gave none in time,
    /// and runs then get the app's own.
    pub fn child_path(&self) -> Option<&OsStr> {
        match self.login_path() {
            LoginPath::Found { path, .. } => Some(path),
            LoginPath::TimedOut | LoginPath::NotUsable | LoginPath::NotGiven => None,
        }
    }

    /// The name the run in `run_dir` has in the menu for this launch.
    pub fn name_of(&self, run_dir: &Path) -> usize {
        let mut runs = self.runs();
        if let Some(name) = runs.names.iter().position(|named| named == run_dir) {
            return name;
        }
        runs.names.push(run_dir.to_path_buf());
        runs.names.len() - 1
    }

    /// Remember what the menu lists, so a later choice is one of these and nothing else.
    pub fn offer(&self, offered: Vec<Candidate>, stoppable: Vec<Started>) {
        let mut runs = self.runs();
        runs.offered = offered;
        runs.stoppable = stoppable;
    }

    /// The run the menu last listed under `name`, if it is still listed.
    pub fn offered(&self, name: usize) -> Option<Candidate> {
        let runs = self.runs();
        let run_dir = runs.names.get(name)?;
        runs.offered
            .iter()
            .find(|run| &run.run_dir == run_dir)
            .cloned()
    }

    /// The started run the menu last listed under `name`, if it is still listed.
    pub fn stoppable(&self, name: usize) -> Option<Started> {
        let runs = self.runs();
        let run_dir = runs.names.get(name)?;
        runs.stoppable
            .iter()
            .find(|run| &run.run_dir == run_dir)
            .cloned()
    }

    /// The runs started in this launch that are still held, by name.
    pub fn started(&self) -> Vec<Started> {
        let mut started: Vec<Started> = self
            .runs()
            .running
            .values()
            .map(|running| running.about.clone())
            .collect();
        started.sort_by(|a, b| {
            a.run_id
                .cmp(&b.run_id)
                .then_with(|| a.run_dir.cmp(&b.run_dir))
        });
        started
    }

    /// Begin a start of the run in `run_dir`, unless one is under way or the app still holds
    /// a run it started there.
    pub fn claim(&self, run_dir: &Path) -> Result<Claim<'_>, String> {
        let mut runs = self.runs();
        if runs.running.contains_key(run_dir) {
            return Err("The app started this run and it is still going.".into());
        }
        if !runs.starting.insert(run_dir.to_path_buf()) {
            return Err("A start of this run is already under way in the app.".into());
        }
        Ok(Claim {
            steering: self,
            run_dir: run_dir.to_path_buf(),
        })
    }

    /// Start the run as `plan` says, its log in `logs`, with the credential `read` gives for
    /// the one secret the run's mode names.
    ///
    /// Everything is looked at once more first: the records, the checkout and the target as
    /// the person was shown them, and that no command drives the run.
    pub fn start(
        &self,
        claim: &Claim<'_>,
        plan: &Plan,
        logs: &Path,
        read: impl FnOnce(Secret) -> Result<String, Unread>,
    ) -> Result<Started, String> {
        if claim.run_dir != plan.records.run_dir {
            return Err("The start under way is of another run.".into());
        }
        plan.still_holds()?;
        require_undriven(&plan.records.run_dir)?;
        let secret = plan.records.secret;
        let value = read(secret).map_err(|why| no_credential(why).to_string())?;
        let at = SystemTime::now()
            .duration_since(SystemTime::UNIX_EPOCH)
            .map_or(0, |since| since.as_secs());
        let (file, log) = open_log(logs, &plan.records.run_id, &plan.records.run_dir, at)?;
        let spawned = command(plan, secret.account(), &value, &file, self.child_path())
            .and_then(|mut command| command.spawn().map_err(|e| e.to_string()));
        drop(value);
        let child = spawned.map_err(|e| format!("The run could not be started: {e}"))?;
        let about = Started {
            run_dir: plan.records.run_dir.clone(),
            run_id: plan.records.run_id.clone(),
            commit: plan.records.commit.clone(),
            account: plan.records.account.clone(),
            log,
        };
        self.runs().running.insert(
            about.run_dir.clone(),
            Running {
                child,
                about: about.clone(),
                stop_asked: false,
            },
        );
        Ok(about)
    }

    /// What became of the run started in `run_dir`. A run seen to have ended is held no more.
    pub fn seen(&self, run_dir: &Path) -> Seen {
        let mut runs = self.runs();
        let Some(running) = runs.running.get_mut(run_dir) else {
            return Seen::NotHeld;
        };
        match running.child.try_wait() {
            Ok(None) => Seen::Going,
            Ok(Some(status)) => {
                let stop_asked = running.stop_asked;
                let about = running.about.clone();
                runs.running.remove(run_dir);
                Seen::Ended(Ended {
                    about,
                    status,
                    stop_asked,
                })
            }
            Err(_) => {
                runs.running.remove(run_dir);
                Seen::NotHeld
            }
        }
    }

    /// Ask the run started in `run_dir` to stop, as a terminal's `kill` would. Only a run this
    /// launch started and has not yet seen end is signalled: its pid is still its own.
    /// Returns whether it was asked.
    pub fn stop(&self, run_dir: &Path) -> bool {
        let mut runs = self.runs();
        let Some(running) = runs.running.get_mut(run_dir) else {
            return false;
        };
        if !matches!(running.child.try_wait(), Ok(None)) {
            return false;
        }
        let Ok(pid) = i32::try_from(running.child.id()) else {
            return false;
        };
        running.stop_asked = true;
        // SAFETY: a child this process spawned and, as just asked, has not yet reaped.
        unsafe { libc::kill(pid, libc::SIGTERM) == 0 }
    }
}

/// What is said of a start whose credential was not read. Only where none is kept is the person
/// sent to sign in: a run goes on only on the token it started on, so a new one in its place
/// could leave it with no way to go on.
fn no_credential(why: Unread) -> &'static str {
    match why {
        Unread::NotKept => {
            "No credential for this run's account is kept in the Keychain. Sign in under \
             physgate → Engine…, then choose the run again."
        }
        Unread::Refused(_) => {
            "macOS did not let the app read this run's token from the Keychain, so nothing was \
             started. That does not say the token is gone: keep it, choose the run again, and \
             allow it when macOS asks."
        }
        Unread::NotText => {
            "What the Keychain keeps for this run's account is not a token, so nothing was \
             started. physgate → Engine… shows what is kept."
        }
    }
}

/// The end of the log at `path`, as text.
fn tail(path: &Path) -> Option<String> {
    let mut file = open_file(path).ok()?;
    let size = file.metadata().ok()?.len();
    file.seek(SeekFrom::Start(size.saturating_sub(LOG_TAIL)))
        .ok()?;
    let mut bytes = Vec::new();
    file.take(LOG_TAIL).read_to_end(&mut bytes).ok()?;
    Some(String::from_utf8_lossy(&bytes).into_owned())
}

/// What the harness printed last of a run that went on and came to a stop: the last object in
/// its log that starts on a line of its own and names a step.
fn printed_end(log: &str) -> Option<serde_json::Map<String, serde_json::Value>> {
    let mut starts: Vec<usize> = Vec::new();
    let mut at = 0;
    for line in log.split_inclusive('\n') {
        if line.trim_end() == "{" {
            starts.push(at);
        }
        at += line.len();
    }
    starts.into_iter().rev().find_map(|from| {
        serde_json::Deserializer::from_str(&log[from..])
            .into_iter::<serde_json::Map<String, serde_json::Value>>()
            .next()?
            .ok()
            .filter(|end| end.get("step").is_some_and(serde_json::Value::is_string))
    })
}

/// Where a run that went on came to a stop, in plain words, from what the harness printed.
fn stopped_at(end: &serde_json::Map<String, serde_json::Value>) -> String {
    let text = |key: &str| {
        end.get(key)
            .and_then(serde_json::Value::as_str)
            .map(|value| one_line(value, LONGEST_VALUE))
    };
    let step = text("step").unwrap_or_default();
    match step.as_str() {
        "wait" => "It waits for a person's decision. Take it in the approval queue, then resume \
                   the run."
            .into(),
        "waiting_for_limit" => text("resume_after").map_or_else(
            || {
                "It waits for the account's usage limit, and when that resets was not given."
                    .to_string()
            },
            |after| {
                format!("It waits for the account's usage limit. It can be resumed after {after}.")
            },
        ),
        "halted" => "It halted. Its record says why: open the run in the app.".into(),
        "escalated" => text("sign_offs_owed").map_or_else(
            || {
                "It ended escalated: something in it is left to a person. Open the run in the \
                 app."
                    .to_string()
            },
            |owed| format!("It ended escalated: a person's sign-off is owed for {owed}."),
        ),
        "unrun" => {
            "It ended with parts of its plan that never ran. Open the run in the app.".into()
        }
        "incomplete" => {
            let restartable = restartable(end);
            if restartable.is_empty() {
                "It ended without every module merged. Open the run in the app.".into()
            } else {
                format!(
                    "It ended without every module merged. A person may restart {}, and then \
                     resume the run.",
                    restartable.join(", ")
                )
            }
        }
        other => format!("It stopped at the step it calls {other}."),
    }
}

/// The modules a run ended without that a person may restart, by the names it printed: one it
/// owes a restart of before anything after it runs, or any that did not merge.
fn restartable(end: &serde_json::Map<String, serde_json::Value>) -> Vec<String> {
    end.get("complete_except")
        .and_then(serde_json::Value::as_array)
        .into_iter()
        .flatten()
        .filter(|module| module.get("restartable") == Some(&serde_json::Value::Bool(true)))
        .filter_map(|module| module.get("subtask")?.as_str())
        .take(MOST_VALUES)
        .map(|id| one_line(id, LONGEST_VALUE))
        .collect()
}

/// A refusal as a dialog shows it: its sentence, then each further value it gave, which often
/// hold the reason itself. Each is one line of its own that hides nothing.
fn refusal_shown(refusal: &crate::server::Refusal) -> String {
    let mut lines = vec![one_line(&refusal.error, 4 * LONGEST_VALUE)];
    lines.extend(
        refusal
            .context
            .iter()
            .take(MOST_VALUES)
            .map(|(key, value)| {
                format!(
                    "{}: {}",
                    one_line(key, LONGEST_VALUE),
                    one_line(value, LONGEST_VALUE)
                )
            }),
    );
    lines.join("\n")
}

/// What is said when a run the app started has ended, if anything is: where it stopped, or the
/// harness's own refusal, read from the run's log. Nothing is said of a run that ended well, or
/// that stopped because the app asked it to.
pub fn outcome(ended: &Ended) -> Option<String> {
    if ended.status.success() {
        return None;
    }
    let id = &ended.about.run_id;
    let log = shown(&ended.about.log);
    if ended.stop_asked {
        if ended.status.signal() == Some(libc::SIGTERM) {
            return None;
        }
        return Some(without_commands(&format!(
            "Run {id} was asked to stop and did not end as a stopped run does. Some of its \
             sessions may still be going.\n\nWhat it wrote is in {log}"
        )));
    }
    let written = tail(&ended.about.log).unwrap_or_default();
    if let Some(end) = printed_end(&written) {
        // It went on, and this is where it stopped: no failure, and no refusal.
        return Some(without_commands(&format!(
            "Run {id} stopped.\n\n{}\n\nEverything it wrote is in {log}",
            stopped_at(&end)
        )));
    }
    let reason = crate::server::refusal_in(&written).map_or_else(
        || "It wrote no reason of its own.".to_string(),
        |refusal| refusal_shown(&refusal),
    );
    // The harness's reason is never blanked: only a command in it is left out.
    Some(without_commands(&format!(
        "Run {id} did not go on.\n\n{reason}\n\nEverything it wrote is in {log}"
    )))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testdir::TestDir;
    use std::os::unix::ffi::OsStrExt;
    use std::os::unix::fs::symlink;
    use std::thread;
    use std::time::{Duration, Instant};

    /// A made-up value in no credential's shape, for what a test plants or injects.
    const PLANTED: &str = "made-up-value-planted-by-a-test";
    const INJECTED: &str = "made-up-value-read-for-this-start";

    /// A change to a run's configuration a row makes.
    type Change = fn(&mut serde_json::Value);

    fn git(folder: &Path, words: &[&str]) -> String {
        let out = Command::new("git")
            .arg("-C")
            .arg(folder)
            .args([
                "-c",
                "user.name=test",
                "-c",
                "user.email=test@example.invalid",
                "-c",
                "commit.gpgsign=false",
                "-c",
                "init.defaultBranch=main",
            ])
            .args(words)
            .output()
            .expect("git runs");
        assert!(
            out.status.success(),
            "git {words:?}: {}",
            String::from_utf8_lossy(&out.stderr)
        );
        String::from_utf8_lossy(&out.stdout).trim().to_string()
    }

    /// A repository in `folder` with one commit; returns that commit.
    fn repository(folder: &Path, ignored: &str) -> String {
        fs::create_dir_all(folder).unwrap();
        git(folder, &["init", "--quiet"]);
        fs::write(folder.join(".gitignore"), ignored).unwrap();
        fs::write(folder.join("pyproject.toml"), "[project]\n").unwrap();
        git(folder, &["add", "."]);
        git(folder, &["commit", "--quiet", "-m", "first"]);
        git(folder, &["rev-parse", "HEAD"])
    }

    /// Put a stand-in entry point in `checkout`: it writes its arguments, its environment,
    /// its process group and what its standard input holds beside itself, says one line on
    /// each output, then does `then`.
    fn stand_in(checkout: &Path, then: &str) -> PathBuf {
        let bin = checkout.join(".venv/bin");
        fs::create_dir_all(&bin).unwrap();
        let seen = checkout.join(".venv/seen");
        fs::create_dir_all(&seen).unwrap();
        let program = bin.join("physgate");
        fs::write(
            &program,
            format!(
                "#!/bin/sh\nseen='{seen}'\n\
                 for word in \"$@\"; do printf '%s\\n' \"$word\"; done > \"$seen/arguments\"\n\
                 /usr/bin/env > \"$seen/environment\"\n\
                 /bin/ps -o pgid= -p $$ > \"$seen/group\"\n\
                 printf '%s' \"$PATH\" > \"$seen/path\"\n\
                 command -v claude > \"$seen/claude\" || echo none > \"$seen/claude\"\n\
                 if read -r line; then echo input > \"$seen/input\"; else echo none > \"$seen/input\"; fi\n\
                 echo 'said on standard output'\n\
                 echo 'said on standard error' >&2\n\
                 touch \"$seen/done\"\n\
                 {then}\n",
                seen = seen.display()
            ),
        )
        .unwrap();
        fs::set_permissions(&program, fs::Permissions::from_mode(0o700)).unwrap();
        seen
    }

    struct Fixture {
        _dir: TestDir,
        /// The test's folder, with the link the temporary folder is reached through resolved.
        root: PathBuf,
        run_dir: PathBuf,
        checkout: PathBuf,
        target: PathBuf,
        commit: String,
        target_head: String,
    }

    impl Fixture {
        fn path(&self, name: &str) -> PathBuf {
            self.root.join(name)
        }

        fn write_config(&self, change: impl FnOnce(&mut serde_json::Value)) {
            let mut config = serde_json::json!({
                "run_id": "run-one",
                "auth": "subscription",
                "seed": 7,
                "target_head": self.target_head,
                "harness": {"commit": self.commit, "clean": true, "uncommitted_sha256": null},
                "account": {"name": "team-a", "token_sha256_prefix": "0123456789ab"},
            });
            change(&mut config);
            fs::write(self.run_dir.join(RUN_CONFIG), config.to_string()).unwrap();
        }

        fn write_events(&self, lines: &[serde_json::Value]) {
            let mut text = String::new();
            for line in lines {
                text.push_str(&line.to_string());
                text.push('\n');
            }
            fs::write(self.run_dir.join(EVENTS), text).unwrap();
        }

        fn install_checked(&self, name: &str) -> serde_json::Value {
            serde_json::json!({"kind": "install_checked", "path": self.path(name), "action": "checked"})
        }

        fn records(&self) -> Result<Records, String> {
            records(&self.run_dir)
        }

        fn plan(&self) -> Plan {
            Plan {
                records: self.records().unwrap(),
                checkout: self.checkout.clone(),
                target: self.target.clone(),
                since: self.commit.clone(),
                finished: false,
            }
        }

        /// The run's own worktree, made in `repository` as a decomposition makes it.
        fn open_worktree(&self, repository: &Path) {
            let place = self.run_dir.join(INTEGRATION);
            let place = place.to_str().unwrap();
            git(
                repository,
                &["worktree", "add", "--quiet", "-b", "run-one", place],
            );
        }
    }

    /// A served folder with one run in it, a checkout at the run's commit with a stand-in
    /// entry point, and a target repository holding the run's commit.
    fn fixture(name: &str) -> Fixture {
        let dir = TestDir::new(name);
        let root = fs::canonicalize(dir.path()).unwrap();
        let checkout = root.join("checkout");
        let commit = repository(&checkout, ".venv/\n");
        let target = root.join("target");
        let target_head = repository(&target, "");
        let run_dir = root.join("served/run-one");
        fs::create_dir_all(&run_dir).unwrap();
        let fixture = Fixture {
            _dir: dir,
            root,
            run_dir,
            checkout,
            target,
            commit,
            target_head,
        };
        fixture.write_config(|_| {});
        fixture.write_events(&[
            serde_json::json!({"kind": "run_started", "seq": 0}),
            fixture.install_checked("hooks-first"),
            serde_json::json!({"kind": "os_layer_checked"}),
            fixture.install_checked("hooks"),
            serde_json::json!({"kind": "resumed", "path": 3}),
        ]);
        fs::write(
            fixture.run_dir.join(REVIEW_ROOT),
            serde_json::json!({"review_root": fixture.path("review")}).to_string(),
        )
        .unwrap();
        stand_in(&fixture.checkout, "exit 0");
        fixture
    }

    fn wait_for(path: &Path) {
        let deadline = Instant::now() + Duration::from_secs(20);
        while !path.exists() {
            assert!(
                Instant::now() < deadline,
                "{} never appeared",
                path.display()
            );
            thread::sleep(Duration::from_millis(20));
        }
    }

    fn ended(steering: &Steering, run_dir: &Path) -> Ended {
        let deadline = Instant::now() + Duration::from_secs(20);
        loop {
            match steering.seen(run_dir) {
                Seen::Ended(ended) => return ended,
                Seen::Going => {
                    assert!(Instant::now() < deadline, "the run never ended");
                    thread::sleep(Duration::from_millis(20));
                }
                Seen::NotHeld => panic!("the run is not held"),
            }
        }
    }

    #[allow(clippy::unnecessary_wraps)] // the shape of the Keychain reader a start is given
    fn injected(secret: Secret) -> Result<String, Unread> {
        assert_eq!(secret, Secret::SubscriptionToken, "only this one is read");
        Ok(INJECTED.into())
    }

    #[test]
    fn every_argument_comes_from_the_runs_own_records() {
        let fixture = fixture("records");
        let records = fixture.records().unwrap();
        assert_eq!(records.run_dir, fixture.run_dir);
        assert_eq!(records.run_id, "run-one");
        assert_eq!(records.commit, fixture.commit);
        assert_eq!(records.target_head, fixture.target_head);
        assert_eq!(records.account, "team-a");
        assert_eq!(records.secret, Secret::SubscriptionToken);
        assert_eq!(
            records.install,
            fixture.path("hooks"),
            "the last check's folder"
        );
        assert_eq!(records.review_root, fixture.path("review"));
        let words = fixture.plan().arguments().unwrap();
        let expected: Vec<std::ffi::OsString> = vec![
            "resume".into(),
            "--run-dir".into(),
            fixture.run_dir.clone().into_os_string(),
            "--target".into(),
            fixture.target.clone().into_os_string(),
            "--install".into(),
            fixture.path("hooks").into_os_string(),
            "--review-root".into(),
            fixture.path("review").into_os_string(),
        ];
        assert_eq!(words, expected);
    }

    #[test]
    fn a_run_no_command_drove_is_started_and_a_driven_one_resumed() {
        let fixture = fixture("verb");
        assert_eq!(fixture.records().unwrap().verb, Verb::Resume);
        // As a decomposition that reviewed its plan leaves it: a hooks folder, no driver yet.
        fixture.write_events(&[
            serde_json::json!({"kind": "run_started"}),
            fixture.install_checked("hooks"),
        ]);
        assert_eq!(fixture.records().unwrap().verb, Verb::Run);
        // With no hooks folder recorded, or no review folder, there is nothing to name.
        fixture.write_events(&[serde_json::json!({"kind": "run_started"})]);
        assert!(fixture.records().unwrap_err().contains("hooks folder"));
        fixture.write_events(&[fixture.install_checked("hooks")]);
        fs::remove_file(fixture.run_dir.join(REVIEW_ROOT)).unwrap();
        assert!(fixture.records().unwrap_err().contains("reviews"));
    }

    #[test]
    fn only_a_run_on_a_subscription_is_eligible() {
        let fixture = fixture("eligible");
        let served = [fixture.path("served")];
        assert_eq!(candidates(&served).len(), 1);
        for auth in ["api_key", "", "Subscription", "subscription "] {
            fixture.write_config(|config| config["auth"] = auth.into());
            assert!(
                fixture.records().unwrap_err().contains("subscription"),
                "{auth:?}"
            );
            assert!(candidates(&served).is_empty(), "{auth:?} is offered");
        }
        assert_eq!(secret_for("subscription"), Some(Secret::SubscriptionToken));
        assert_eq!(secret_for("api_key"), None);
    }

    #[test]
    fn a_link_is_refused_wherever_a_record_is_read() {
        let fixture = fixture("links");
        let served = fixture.path("served");
        // A link to the run, beside it: not offered, and refused if named.
        let linked = served.join("run-linked");
        symlink(&fixture.run_dir, &linked).unwrap();
        let offered = candidates(std::slice::from_ref(&served));
        assert_eq!(offered.len(), 1, "{offered:?}");
        assert_eq!(offered[0].run_dir, fixture.run_dir);
        assert!(records(&linked).unwrap_err().contains("is a link"));
        // A served folder that is itself a link to a run is not offered either.
        assert!(candidates(std::slice::from_ref(&linked)).is_empty());
        // Each record, replaced by a link to a file that reads well.
        for name in [RUN_CONFIG, EVENTS, REVIEW_ROOT] {
            let record = fixture.run_dir.join(name);
            let kept = fixture.path(name);
            fs::rename(&record, &kept).unwrap();
            symlink(&kept, &record).unwrap();
            let refused = fixture.records().unwrap_err();
            assert!(refused.contains("is a link"), "{name}: {refused}");
            assert!(
                candidates(std::slice::from_ref(&served)).is_empty() || name == REVIEW_ROOT,
                "{name}: offered through a link"
            );
            fs::remove_file(&record).unwrap();
            fs::rename(&kept, &record).unwrap();
            assert!(fixture.records().is_ok(), "{name}: restored");
        }
        // Something that is not a file at all.
        fs::remove_file(fixture.run_dir.join(REVIEW_ROOT)).unwrap();
        fs::create_dir(fixture.run_dir.join(REVIEW_ROOT)).unwrap();
        assert!(fixture.records().unwrap_err().contains("is not a file"));
    }

    #[test]
    fn a_record_in_another_shape_is_refused_before_it_reaches_anything() {
        let fixture = fixture("shapes");
        let changes: [(&str, Change); 9] = [
            ("a flag for a commit", |c| {
                c["harness"]["commit"] = "--upload-pack=x".into();
            }),
            ("a short commit", |c| {
                c["harness"]["commit"] = "abc1234".into();
            }),
            ("no commit", |c| {
                c["harness"]["commit"] = serde_json::Value::Null;
            }),
            ("uncommitted code", |c| {
                c["harness"]["clean"] = false.into();
            }),
            ("a flag for the target's commit", |c| {
                c["target_head"] = "-e".into();
            }),
            ("a run id with a line break", |c| {
                c["run_id"] = "run\nApprove".into();
            }),
            ("a run id with a space", |c| {
                c["run_id"] = "run one".into();
            }),
            ("an account with a line break", |c| {
                c["account"]["name"] = "a\nb".into();
            }),
            ("no account", |c| {
                c["account"] = serde_json::Value::Null;
            }),
        ];
        for (what, change) in changes {
            fixture.write_config(change);
            assert!(fixture.records().is_err(), "{what} was taken");
        }
        let upper = fixture.commit.to_uppercase();
        fixture.write_config(|c| c["harness"]["commit"] = upper.into());
        assert!(fixture.records().is_err(), "an upper-case commit was taken");
        fixture.write_config(|_| {});
        assert!(fixture.records().is_ok());
        // A hooks folder or a review folder that is no absolute, plain path.
        for place in ["--confirm", "relative/hooks", "/hooks\nwith a break", ""] {
            fixture.write_events(&[serde_json::json!({"kind": "install_checked", "path": place})]);
            assert!(fixture.records().is_err(), "{place:?} as the hooks folder");
        }
        fixture.write_events(&[fixture.install_checked("hooks")]);
        for place in ["--confirm", "relative/review", "/review\twith a tab"] {
            fs::write(
                fixture.run_dir.join(REVIEW_ROOT),
                serde_json::json!({"review_root": place}).to_string(),
            )
            .unwrap();
            assert!(fixture.records().is_err(), "{place:?} as the review folder");
        }
        // Text that is not a record at all, and a record too large to be one.
        fs::write(fixture.run_dir.join(RUN_CONFIG), "{ not json").unwrap();
        assert!(fixture.records().unwrap_err().contains("does not read"));
        let large = usize::try_from(LARGEST_RECORD).unwrap() + 1;
        fs::write(fixture.run_dir.join(RUN_CONFIG), " ".repeat(large)).unwrap();
        assert!(fixture.records().unwrap_err().contains("too large"));
    }

    #[test]
    fn the_newest_runs_are_offered_each_once_and_a_served_run_is_offered_itself() {
        let fixture = fixture("offered");
        let served = fixture.path("served");
        // A second run, and folders that are no run.
        let second = served.join("run-two");
        fs::create_dir_all(&second).unwrap();
        fs::copy(fixture.run_dir.join(RUN_CONFIG), second.join(RUN_CONFIG)).unwrap();
        fs::write(second.join(EVENTS), "").unwrap();
        fs::create_dir(served.join("not-a-run")).unwrap();
        fs::create_dir(served.join("no-log")).unwrap();
        fs::copy(
            fixture.run_dir.join(RUN_CONFIG),
            served.join("no-log").join(RUN_CONFIG),
        )
        .unwrap();
        let old =
            fs::FileTimes::new().set_modified(SystemTime::UNIX_EPOCH + Duration::from_secs(1));
        File::options()
            .write(true)
            .open(second.join(EVENTS))
            .unwrap()
            .set_times(old)
            .unwrap();
        let offered = candidates(std::slice::from_ref(&served));
        let folders: Vec<&Path> = offered.iter().map(|run| run.run_dir.as_path()).collect();
        assert_eq!(folders, [fixture.run_dir.as_path(), second.as_path()]);
        // The same folder served twice, and a run served by itself: each run once.
        let twice = [served.clone(), served.clone(), fixture.run_dir.clone()];
        assert_eq!(candidates(&twice).len(), 2);
        assert_eq!(
            candidates(std::slice::from_ref(&fixture.run_dir)),
            [Candidate {
                run_dir: fixture.run_dir.clone(),
                run_id: "run-one".into()
            }]
        );
        assert!(candidates(&[fixture.path("absent")]).is_empty());
    }

    /// A lock on a run folder this test holds, given back when it is dropped.
    struct Held(File);

    impl Drop for Held {
        fn drop(&mut self) {
            // Given back by name, not only by closing: a child another test forks in parallel
            // holds a copy of this descriptor until its program starts, and the lock would
            // outlive the close for that moment.
            // SAFETY: `flock` on a descriptor this test owns.
            unsafe {
                libc::flock(self.0.as_raw_fd(), libc::LOCK_UN);
            }
        }
    }

    /// Hold the run folder's lock as `how` says (alone, as a driver does, or shared, as a look
    /// or a sweep does), until the returned hold is dropped.
    fn drive(run_dir: &Path, how: i32) -> Held {
        let folder = File::open(run_dir).unwrap();
        // SAFETY: `flock` on a descriptor this test owns.
        let taken = unsafe { libc::flock(folder.as_raw_fd(), how | libc::LOCK_NB) };
        assert_eq!(taken, 0, "the lock was taken");
        Held(folder)
    }

    #[test]
    fn a_run_a_command_drives_is_refused_and_one_left_is_not() {
        let fixture = fixture("driven");
        assert!(!driven(&fixture.run_dir).unwrap());
        assert!(require_undriven(&fixture.run_dir).is_ok());
        // Held shared, as another command's look holds it: not taken for free either.
        let looking = drive(&fixture.run_dir, libc::LOCK_SH);
        assert!(driven(&fixture.run_dir).unwrap());
        drop(looking);
        assert!(!driven(&fixture.run_dir).unwrap());
        // Held alone, as `run`, `resume` and `decompose` hold it while they drive.
        let driver = drive(&fixture.run_dir, libc::LOCK_EX);
        assert!(driven(&fixture.run_dir).unwrap());
        assert_eq!(
            require_undriven(&fixture.run_dir),
            Err(ALREADY_DRIVEN.to_string())
        );
        // The start itself refuses it, after the confirmation, and starts nothing.
        let steering = Steering::with_path(None);
        let claim = steering.claim(&fixture.run_dir).unwrap();
        let logs = fixture.path("logs");
        let refused = steering
            .start(&claim, &fixture.plan(), &logs, injected)
            .unwrap_err();
        assert_eq!(refused, ALREADY_DRIVEN);
        assert!(!fixture.checkout.join(".venv/seen/arguments").exists());
        assert!(steering.started().is_empty());
        // Asking took no lock that stays: the driver's is still the only one, and once it
        // goes the run is free.
        drop(driver);
        assert!(!driven(&fixture.run_dir).unwrap());
        // A folder that cannot be asked is refused, never taken for free.
        assert!(require_undriven(&fixture.path("absent")).is_err());
    }

    #[test]
    fn the_checkout_is_the_one_at_the_runs_commit_clean_with_its_environment() {
        let fixture = fixture("checkout");
        let other = fixture.path("other");
        let other_commit = repository(&other, ".venv/\nextra\n");
        assert_ne!(other_commit, fixture.commit);
        let worktrees = [
            fixture.path("absent"),
            other.clone(),
            fixture.checkout.clone(),
        ];
        assert_eq!(
            checkout_for(&fixture.commit, &worktrees),
            Ok(fixture.checkout.clone())
        );
        // No checkout at the commit: refused, naming the commit.
        let refused = checkout_for(&fixture.commit, std::slice::from_ref(&other)).unwrap_err();
        assert!(refused.contains(&fixture.commit), "{refused}");
        assert!(refused.contains("no checkout"), "{refused}");
        // At the commit, with no environment.
        let refused = checkout_for(&other_commit, &worktrees).unwrap_err();
        assert!(
            refused.contains(&other_commit) && refused.contains("no environment"),
            "{refused}"
        );
        // At the commit, with something uncommitted: a changed file, then an untracked one.
        fs::write(
            fixture.checkout.join("pyproject.toml"),
            "[project]\n# edited\n",
        )
        .unwrap();
        let refused = checkout_for(&fixture.commit, &worktrees).unwrap_err();
        assert!(
            refused.contains(&fixture.commit) && refused.contains("not committed"),
            "{refused}"
        );
        fs::write(fixture.checkout.join("pyproject.toml"), "[project]\n").unwrap();
        assert!(checkout_for(&fixture.commit, &worktrees).is_ok());
        fs::write(fixture.checkout.join("new-file"), "x").unwrap();
        assert!(checkout_for(&fixture.commit, &worktrees).is_err());
        // What is not a commit id never reaches the history tool.
        assert!(checkout_for("HEAD", &worktrees).is_err());
        assert!(checkout_for("--all", &worktrees).is_err());
    }

    #[test]
    fn the_target_must_hold_the_commit_the_run_was_made_on() {
        let fixture = fixture("target");
        assert!(require_target(&fixture.target, &fixture.records().unwrap()).is_ok());
        // The target has moved on since: it still holds the commit.
        fs::write(fixture.target.join("later"), "x").unwrap();
        git(&fixture.target, &["add", "."]);
        git(&fixture.target, &["commit", "--quiet", "-m", "later"]);
        assert!(require_target(&fixture.target, &fixture.records().unwrap()).is_ok());
        // Another repository does not, nor does a folder that is none.
        let refused = require_target(&fixture.checkout, &fixture.records().unwrap()).unwrap_err();
        assert!(refused.contains(&fixture.target_head), "{refused}");
        assert!(require_target(&fixture.path("served"), &fixture.records().unwrap()).is_err());
        // A link to the target, a relative path, and a head that is no commit id.
        let linked = fixture.path("target-linked");
        symlink(&fixture.target, &linked).unwrap();
        assert!(require_target(&linked, &fixture.records().unwrap())
            .unwrap_err()
            .contains("is a link"));
        assert!(require_target(Path::new("target"), &fixture.records().unwrap()).is_err());
        let no_commit = Records {
            target_head: "HEAD".into(),
            ..fixture.records().unwrap()
        };
        assert!(require_target(&fixture.target, &no_commit).is_err());
    }

    #[test]
    fn the_target_is_the_repository_the_run_s_own_worktree_belongs_to() {
        let fixture = fixture("own-target");
        // An older folder copy and a fresh clone, both holding the commit the run was made on.
        let copy = fixture.path("copy");
        let copied = Command::new("/bin/cp")
            .arg("-R")
            .args([&fixture.target, &copy])
            .status()
            .unwrap();
        assert!(copied.success());
        let clone = fixture.path("clone");
        git(
            &fixture.root,
            &[
                "clone",
                "--quiet",
                fixture.target.to_str().unwrap(),
                clone.to_str().unwrap(),
            ],
        );
        let records = fixture.records().unwrap();
        // With no worktree of the run's own there, nothing says whose it is.
        assert!(require_target(&copy, &records).is_ok());
        fixture.open_worktree(&fixture.target);
        assert_eq!(require_target(&fixture.target, &records), Ok(()));
        for other in [&copy, &clone] {
            let refused = require_target(other, &records).unwrap_err();
            assert!(refused.contains("not the repository"), "{refused}");
            assert!(refused.contains(&shown(&fixture.target)), "{refused}");
            assert!(!crate::commands::names_a_command(&refused), "{refused}");
        }
        // Another worktree of the run's repository is that repository.
        let beside = fixture.path("beside");
        git(
            &fixture.target,
            &[
                "worktree",
                "add",
                "--quiet",
                "-b",
                "beside",
                beside.to_str().unwrap(),
            ],
        );
        assert_eq!(require_target(&beside, &records), Ok(()));
        // The start holds the run to it once more, and starts nothing elsewhere.
        let steering = Steering::with_path(None);
        let claim = steering.claim(&fixture.run_dir).unwrap();
        let plan = Plan {
            target: copy.clone(),
            ..fixture.plan()
        };
        let refused = steering
            .start(&claim, &plan, &fixture.path("logs"), injected)
            .unwrap_err();
        assert!(refused.contains("not the repository"), "{refused}");
        // A worktree that names no repository that is there accepts none, the right one included.
        fs::rename(&fixture.target, fixture.path("moved")).unwrap();
        let refused = require_target(&fixture.path("moved"), &records).unwrap_err();
        assert!(refused.contains("names no repository"), "{refused}");
    }

    #[test]
    fn a_worktree_that_names_its_repository_by_a_relative_path_is_read_as_git_reads_it() {
        let fixture = fixture("relative-target");
        // The pointer git writes with `worktree.useRelativePaths` set, written here by hand, so
        // the test needs no recent git.
        let relative = |worktree: &Path, pointer: &str| {
            let dot = worktree.join(".git");
            let named = fs::read_to_string(&dot).unwrap();
            let named = Path::new(named.strip_prefix("gitdir:").unwrap().trim());
            assert_eq!(
                fs::canonicalize(worktree.join(pointer)).unwrap(),
                fs::canonicalize(named).unwrap(),
                "the row names the same place"
            );
            fs::write(&dot, format!("gitdir: {pointer}\n")).unwrap();
        };
        let clone = fixture.path("clone");
        git(
            &fixture.root,
            &[
                "clone",
                "--quiet",
                fixture.target.to_str().unwrap(),
                clone.to_str().unwrap(),
            ],
        );
        let records = fixture.records().unwrap();
        fixture.open_worktree(&fixture.target);
        let own = fixture.run_dir.join(INTEGRATION);
        let up = "../".repeat(
            own.strip_prefix(&fixture.root)
                .unwrap()
                .components()
                .count(),
        );
        let name = own.file_name().unwrap().to_str().unwrap();
        relative(&own, &format!("{up}target/.git/worktrees/{name}"));
        assert_eq!(require_target(&fixture.target, &records), Ok(()));
        // A target that is itself a worktree with such a pointer is that repository too.
        let beside = fixture.path("beside");
        git(
            &fixture.target,
            &[
                "worktree",
                "add",
                "--quiet",
                "-b",
                "beside",
                beside.to_str().unwrap(),
            ],
        );
        relative(&beside, "../target/.git/worktrees/beside");
        assert_eq!(require_target(&beside, &records), Ok(()));
        // Another repository stays refused, for being another one.
        let refused = require_target(&clone, &records).unwrap_err();
        assert!(refused.contains("not the repository"), "{refused}");
        // A pointer that names nothing names no repository, wherever the worktree lies.
        for nothing in ["gitdir:\n", "gitdir: \n"] {
            fs::write(own.join(".git"), nothing).unwrap();
            assert_eq!(shared_git_dir(&own), None, "{nothing:?}");
            let refused = require_target(&fixture.target, &records).unwrap_err();
            assert!(refused.contains("names no repository"), "{refused}");
        }
    }

    #[test]
    fn a_target_is_remembered_only_once_the_run_has_started_with_it() {
        let menu = code(include_str!("menu.rs"));
        let picking = menu
            .split("fn target_for(")
            .nth(1)
            .and_then(|rest| rest.split("\n}\n").next())
            .unwrap();
        assert!(!picking.contains("change_settings"), "{picking}");
        let starting = menu.split("fn start_offered(").nth(1).unwrap();
        let started = starting.find("steering.start(").unwrap();
        let kept = starting.find("s.targets.insert(").unwrap();
        assert!(started < kept);
    }

    #[test]
    fn a_finished_run_is_said_to_be_finished_before_it_is_resumed() {
        let fixture = fixture("finished");
        let records = fixture.records().unwrap();
        let python = fixture.checkout.join(".venv/bin/python");
        let answering = |body: &str| {
            fs::write(&python, format!("#!/bin/sh\n{body}\n")).unwrap();
            fs::set_permissions(&python, fs::Permissions::from_mode(0o700)).unwrap();
            is_finished(&fixture.checkout, &records)
        };
        assert!(
            !is_finished(&fixture.checkout, &records),
            "nothing to ask says nothing"
        );
        // Asked of the run's own log, and nothing else.
        let log = fixture.run_dir.join(EVENTS);
        let asked = format!("[ \"$5\" = '{}' ] && echo done", log.display());
        assert!(answering(&asked));
        for body in ["echo wait", "echo done; exit 1", "echo undone", "true"] {
            assert!(!answering(body), "{body}");
        }
        let plan = fixture.plan();
        assert!(!confirmation(&plan).unwrap().contains("it is finished"));
        let finished = confirmation(&Plan {
            finished: true,
            ..plan
        })
        .unwrap();
        assert!(
            finished.contains("Its log says it is finished"),
            "{finished}"
        );
        assert!(finished.contains("only adds lines"), "{finished}");
        // A run no command drove is never asked about.
        assert!(answering("echo done"));
        let undriven = Records {
            verb: Verb::Run,
            ..records.clone()
        };
        assert!(!is_finished(&fixture.checkout, &undriven));
    }

    #[test]
    fn the_confirmation_names_the_run_the_commit_and_the_account() {
        let fixture = fixture("confirmation");
        let plan = fixture.plan();
        let text = confirmation(&plan).unwrap();
        assert!(text.starts_with("Resume run run-one?"), "{text}");
        assert!(
            text.contains(&format!("Commit: {}", fixture.commit)),
            "{text}"
        );
        assert!(text.contains("Account: team-a"), "{text}");
        for place in [
            &plan.checkout,
            &plan.target,
            &plan.records.install,
            &plan.records.review_root,
            &plan.records.run_dir,
        ] {
            assert!(
                text.contains(&shown(place)),
                "{} is not named",
                place.display()
            );
        }
        assert!(!crate::commands::names_a_command(&text), "{text}");
        let never_driven = Plan {
            records: Records {
                verb: Verb::Run,
                ..plan.records.clone()
            },
            ..plan.clone()
        };
        assert!(confirmation(&never_driven)
            .unwrap()
            .starts_with("Start run run-one?"));
        // A folder whose name would be left out of what is shown, or would break its lines:
        // nothing is asked, so nothing is started on a half-shown text.
        for crafted in ["/t/scripts/build-x", "/t/a\nAccount: other", "relative"] {
            let hidden = Plan {
                target: PathBuf::from(crafted),
                ..plan.clone()
            };
            assert!(confirmation(&hidden).is_err(), "{crafted:?}");
        }
        let stop = stop_confirmation(&Started {
            run_dir: plan.records.run_dir.clone(),
            run_id: plan.records.run_id.clone(),
            commit: plan.records.commit.clone(),
            account: plan.records.account.clone(),
            log: fixture.path("log"),
        });
        assert!(stop.starts_with("Stop run run-one?"), "{stop}");
        assert!(
            stop.contains(&fixture.commit) && stop.contains("team-a"),
            "{stop}"
        );
        assert!(
            stop.contains(&format!("Run folder: {}", shown(&fixture.run_dir))),
            "a copy of the run has the same id, commit and account: {stop}"
        );
    }

    fn mode(path: &Path) -> u32 {
        fs::metadata(path).unwrap().permissions().mode() & 0o777
    }

    #[test]
    fn the_log_is_owner_only_and_never_in_the_runs_folder() {
        let fixture = fixture("log");
        let logs = fixture.path("logs");
        let (file, path) = open_log(&logs, "run-one", &fixture.run_dir, 17).unwrap();
        drop(file);
        assert_eq!(path, logs.join("run-one.17.log"));
        assert_eq!(mode(&path), 0o600);
        assert_eq!(mode(&logs), 0o700);
        // The same start's log is never opened twice, nor written through a link.
        assert!(open_log(&logs, "run-one", &fixture.run_dir, 17).is_err());
        symlink(fixture.run_dir.join(EVENTS), logs.join("run-one.18.log")).unwrap();
        assert!(open_log(&logs, "run-one", &fixture.run_dir, 18).is_err());
        // A log folder that already exists with wider permissions is narrowed.
        let wide = fixture.path("wide");
        fs::create_dir(&wide).unwrap();
        fs::set_permissions(&wide, fs::Permissions::from_mode(0o755)).unwrap();
        open_log(&wide, "run-one", &fixture.run_dir, 1).unwrap();
        assert_eq!(mode(&wide), 0o700);
        // Inside the run's folder, by any spelling, or through a link: refused, nothing made.
        let before = fs::read_dir(&fixture.run_dir).unwrap().count();
        let inside = fixture.run_dir.join("logs");
        assert!(open_log(&inside, "run-one", &fixture.run_dir, 1)
            .unwrap_err()
            .contains("inside the run's own folder"));
        assert!(open_log(&fixture.run_dir, "run-one", &fixture.run_dir, 1).is_err());
        let linked = fixture.path("logs-linked");
        symlink(&fixture.run_dir, &linked).unwrap();
        assert!(open_log(&linked, "run-one", &fixture.run_dir, 1).is_err());
        assert_eq!(fs::read_dir(&fixture.run_dir).unwrap().count(), before);
        // A log folder that is a link to anywhere else is not written through either.
        let elsewhere = fixture.path("logs-elsewhere");
        symlink(&wide, &elsewhere).unwrap();
        assert!(open_log(&elsewhere, "run-one", &fixture.run_dir, 2)
            .unwrap_err()
            .contains("is a link"));
        // A run id that is no run id names no file.
        assert!(open_log(&logs, "../run", &fixture.run_dir, 1).is_err());
    }

    /// Run in a child copy of the test binary (see below), whose environment holds both
    /// credential variables: the shared test process's own environment is never changed.
    #[test]
    #[ignore = "run only in a child process, by the test below"]
    fn child_starts_a_run_with_both_variables_set() {
        for name in credential_variables() {
            assert_eq!(
                std::env::var(name).as_deref(),
                Ok(PLANTED),
                "{name} is not in this process's environment, so the row would prove nothing"
            );
        }
        let fixture = fixture("start");
        let seen = stand_in(&fixture.checkout, "exit 0");
        let steering = Steering::with_path(None);
        let claim = steering.claim(&fixture.run_dir).unwrap();
        let logs = fixture.path("logs");
        let plan = fixture.plan();
        let started = steering.start(&claim, &plan, &logs, injected).unwrap();
        drop(claim);
        assert_eq!(steering.started(), std::slice::from_ref(&started));
        let ended = ended(&steering, &fixture.run_dir);
        assert!(ended.status.success());
        assert!(
            outcome(&ended).is_none(),
            "a run that ended well says nothing"
        );
        assert!(steering.started().is_empty());

        // The arguments: exactly the plan's, each one argument.
        let arguments = fs::read_to_string(seen.join("arguments")).unwrap();
        let expected: Vec<String> = plan
            .arguments()
            .unwrap()
            .iter()
            .map(|word| word.to_string_lossy().into_owned())
            .collect();
        assert_eq!(arguments.lines().collect::<Vec<_>>(), expected);

        // The environment: of the two credential variables only the one the run's mode
        // names, holding what was read for this start, and nothing of what was inherited.
        let environment = fs::read_to_string(seen.join("environment")).unwrap();
        let lines: Vec<&str> = environment.lines().collect();
        assert!(lines.contains(&format!("CLAUDE_CODE_OAUTH_TOKEN={INJECTED}").as_str()));
        assert!(
            !environment.contains("ANTHROPIC_API_KEY"),
            "the other credential variable reached the run"
        );
        assert!(
            !environment.contains(PLANTED),
            "an inherited value reached the run"
        );
        assert!(lines.iter().any(|line| line.starts_with("PATH=")));

        // A process group of its own, and no standard input.
        let group: i32 = fs::read_to_string(seen.join("group"))
            .unwrap()
            .trim()
            .parse()
            .unwrap();
        // SAFETY: asks this process's own group.
        let own = unsafe { libc::getpgrp() };
        assert_ne!(group, own, "the run shares the app's process group");
        assert_eq!(
            fs::read_to_string(seen.join("input")).unwrap().trim(),
            "none"
        );

        // The log: owner-only, outside the run's folder, holding both outputs and no secret.
        assert_eq!(mode(&started.log), 0o600);
        assert!(started.log.starts_with(&logs));
        assert!(!crate::config::within(&started.log, &fixture.run_dir));
        let log = fs::read_to_string(&started.log).unwrap();
        assert!(log.contains("said on standard output") && log.contains("said on standard error"));
        assert!(!log.contains(INJECTED));
        // Nothing the start wrote anywhere holds the credential but the stand-in's own record.
        for entry in fs::read_dir(&fixture.run_dir).unwrap().flatten() {
            if entry.path().is_file() {
                let text = fs::read(entry.path()).unwrap();
                assert!(!String::from_utf8_lossy(&text).contains(INJECTED));
            }
        }
    }

    #[test]
    fn only_the_credential_the_run_names_reaches_it_in_a_group_of_its_own() {
        let mut child = Command::new(std::env::current_exe().unwrap());
        child.args([
            "--ignored",
            "--exact",
            "steering::tests::child_starts_a_run_with_both_variables_set",
            "--test-threads=1",
        ]);
        for name in credential_variables() {
            child.env(name, PLANTED);
        }
        let out = child.output().unwrap();
        let said = String::from_utf8_lossy(&out.stdout);
        assert!(
            out.status.success() && said.contains("1 passed"),
            "{:?}\n{said}",
            out.status
        );
    }

    #[test]
    fn no_child_started_here_inherits_a_credential_variable() {
        let fixture = fixture("inherits");
        let (log, _) = open_log(&fixture.path("logs"), "run-one", &fixture.run_dir, 1).unwrap();
        let command = command(
            &fixture.plan(),
            "CLAUDE_CODE_OAUTH_TOKEN",
            INJECTED,
            &log,
            Some(OsStr::new("/login/bin:/usr/bin")),
        )
        .unwrap();
        let set: Vec<(String, Option<String>)> = command
            .get_envs()
            .map(|(name, value)| {
                (
                    name.to_string_lossy().into_owned(),
                    value.map(|v| v.to_string_lossy().into_owned()),
                )
            })
            .collect();
        assert_eq!(
            set,
            [
                ("ANTHROPIC_API_KEY".to_string(), None),
                (
                    "CLAUDE_CODE_OAUTH_TOKEN".to_string(),
                    Some(INJECTED.to_string())
                ),
                ("PATH".to_string(), Some("/login/bin:/usr/bin".to_string())),
            ]
        );
        let mut asked = Command::new("git");
        let dropped: Vec<String> = without_credentials(&mut asked)
            .get_envs()
            .filter(|(_, value)| value.is_none())
            .map(|(name, _)| name.to_string_lossy().into_owned())
            .collect();
        assert_eq!(dropped, ["ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"]);
    }

    /// What an app opened from the Dock or Finder has as its `PATH`.
    const FINDER_PATH: &str = "/usr/bin:/bin:/usr/sbin:/sbin";

    /// A login shell that stands in for the user's: its profile puts `bin` first and prints a
    /// line of its own, then it runs what it is asked with `-lc`.
    fn login_shell(root: &Path, bin: &Path) -> PathBuf {
        let shell = root.join("login-shell");
        fs::write(
            &shell,
            format!(
                "#!/bin/sh\nPATH='{bin}':\"$PATH\"; export PATH\n\
                 echo 'a line the profile printed'\n\
                 [ \"$1\" = -lc ] || exit 9\n\
                 exec /bin/sh -c \"$2\"\n",
                bin = bin.display()
            ),
        )
        .unwrap();
        fs::set_permissions(&shell, fs::Permissions::from_mode(0o700)).unwrap();
        shell
    }

    #[test]
    fn a_run_started_from_an_app_with_finder_s_path_still_finds_what_the_harness_needs() {
        let fixture = fixture("login-path");
        // Claude Code, where only the user's login shell puts it on the PATH.
        let bin = fixture.path("user-bin");
        fs::create_dir_all(&bin).unwrap();
        let claude = bin.join("claude");
        fs::write(&claude, "#!/bin/sh\n").unwrap();
        fs::set_permissions(&claude, fs::Permissions::from_mode(0o700)).unwrap();
        // The login shell is asked from an app with Finder's short PATH.
        let mut asked = login_shell_command(&login_shell(&fixture.root, &bin));
        asked.env("PATH", FINDER_PATH);
        let LoginPath::Found {
            path: resolved,
            dropped: 0,
        } = ask_login_path(asked, LOGIN_PATH_LIMIT)
        else {
            panic!("the login shell gave no PATH");
        };
        assert_eq!(
            resolved,
            OsString::from(format!("{}:{FINDER_PATH}", bin.display()))
        );
        // Started with it, the run finds Claude Code where the login shell said; started with
        // Finder's PATH alone, it would not.
        for (path, finds) in [
            (Some(resolved.clone()), true),
            (Some(FINDER_PATH.into()), false),
        ] {
            let seen = stand_in(&fixture.checkout, "exit 0");
            let logs = fixture.path(&format!("logs-{finds}"));
            let steering = Steering::with_path(path.clone());
            let claim = steering.claim(&fixture.run_dir).unwrap();
            steering
                .start(&claim, &fixture.plan(), &logs, injected)
                .unwrap();
            drop(claim);
            assert!(ended(&steering, &fixture.run_dir).status.success());
            assert_eq!(
                fs::read_to_string(seen.join("path")).unwrap(),
                path.unwrap().to_string_lossy()
            );
            let found = fs::read_to_string(seen.join("claude")).unwrap();
            if finds {
                assert_eq!(found.trim(), claude.display().to_string());
            } else {
                assert_eq!(found.trim(), "none", "{found}");
            }
            fs::remove_dir_all(&seen).unwrap();
        }
    }

    #[test]
    fn the_login_shell_is_asked_for_its_path_and_nothing_else() {
        let command = login_shell_command(Path::new(LOGIN_SHELL));
        assert_eq!(command.get_program(), LOGIN_SHELL);
        let words: Vec<&OsStr> = command.get_args().collect();
        assert_eq!(words, [OsStr::new("-lc"), OsStr::new(PATH_ASKED)]);
        // One variable is read, and it is PATH, between the two lines that mark the answer.
        assert_eq!(PATH_ASKED.matches('$').count(), 1);
        assert!(PATH_ASKED.ends_with(PATH_END));
        assert!(PATH_ASKED.contains(&format!("{PATH_START} \"$PATH\" {PATH_END}")));
        // The shell gets neither credential variable.
        let dropped: Vec<String> = command
            .get_envs()
            .filter(|(_, value)| value.is_none())
            .map(|(name, _)| name.to_string_lossy().into_owned())
            .collect();
        assert_eq!(dropped, ["ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"]);
        assert_eq!(Steering::with_path(None).child_path(), None);
    }

    #[test]
    fn the_absolute_entries_of_the_login_path_are_kept_and_the_others_counted() {
        let dir = TestDir::new("login-path-shapes");
        let root = fs::canonicalize(dir.path()).unwrap();
        // A profile that prints lines before and after what the shell is asked for.
        let printing = |printed: &str| {
            let shell = root.join("printing-shell");
            fs::write(
                &shell,
                format!(
                    "#!/bin/sh\necho /noise\nPATH='{printed}'; export PATH\n\
                     /bin/sh -c \"$2\"\necho /later\n"
                ),
            )
            .unwrap();
            fs::set_permissions(&shell, fs::Permissions::from_mode(0o700)).unwrap();
            ask_login_path(login_shell_command(&shell), LOGIN_PATH_LIMIT)
        };
        for (printed, kept, dropped) in [
            // The list alone, not what is printed before or after it.
            ("/user/bin:/usr/bin", "/user/bin:/usr/bin", 0),
            ("relative/bin:/usr/bin", "/usr/bin", 1),
            ("/usr/bin::/bin", "/usr/bin:/bin", 1),
            (
                ":/z/bin:.:/a/bin:~/bin:../b:/z/bin:",
                "/z/bin:/a/bin:/z/bin",
                5,
            ),
        ] {
            assert_eq!(
                printing(printed),
                LoginPath::Found {
                    path: kept.into(),
                    dropped
                },
                "{printed:?}"
            );
        }
        let too_long = format!("/{}", "a".repeat(LONGEST_PATH));
        for printed in [
            // No absolute entry is left.
            "relative/bin",
            ".",
            "::",
            // A character that does not show refuses the whole list, in an entry that would
            // have been left out too.
            "/a\tb",
            "/a\u{2028}b",
            "/usr/bin:relative\tbin",
            "relative\u{200b}bin:/usr/bin",
            // A line break is such a character: no line of the list is taken for the whole.
            "/opt/tools/bin:/opt/more\nnotes:/usr/bin",
            "/opt/tools/bin\n/usr/bin",
            "/usr/bin\n",
            "\n/usr/bin",
            "/usr/bin\r",
            too_long.as_str(),
        ] {
            assert_eq!(printing(printed), LoginPath::NotUsable, "{printed:?}");
        }
        assert_eq!(printing(""), LoginPath::NotGiven);
        // A shell that fails gives none, and the run then gets the app's own.
        assert_eq!(
            ask_login_path(login_shell_command(&root.join("absent")), LOGIN_PATH_LIMIT),
            LoginPath::NotGiven
        );
    }

    #[test]
    fn a_login_shell_that_does_not_answer_in_time_is_waited_for_no_longer() {
        let dir = TestDir::new("login-path-time");
        let root = fs::canonicalize(dir.path()).unwrap();
        let shell = |name: &str, body: &str| {
            let shell = root.join(name);
            fs::write(&shell, format!("#!/bin/sh\n{body}\n")).unwrap();
            fs::set_permissions(&shell, fs::Permissions::from_mode(0o700)).unwrap();
            login_shell_command(&shell)
        };
        let limit = Duration::from_millis(800);
        // The profile leaves a job holding the shell's output, and the shell never answers.
        let began = Instant::now();
        let asked = ask_login_path(shell("silent", "( sleep 6 ) &\nexit 0"), limit);
        assert_eq!(asked, LoginPath::TimedOut);
        assert!(
            began.elapsed() < Duration::from_secs(4),
            "{:?}",
            began.elapsed()
        );
        // The same job, but the shell answers: taken at once, the job not waited for.
        let began = Instant::now();
        let asked = ask_login_path(
            shell("answering", "( sleep 6 ) &\nexec /bin/sh -c \"$2\""),
            limit,
        );
        assert!(matches!(asked, LoginPath::Found { .. }), "{asked:?}");
        assert!(
            began.elapsed() < Duration::from_secs(4),
            "{:?}",
            began.elapsed()
        );
        // A shell that hangs is not waited for either.
        let began = Instant::now();
        assert_eq!(
            ask_login_path(shell("hanging", "sleep 6"), limit),
            LoginPath::TimedOut
        );
        assert!(
            began.elapsed() < Duration::from_secs(4),
            "{:?}",
            began.elapsed()
        );
    }

    #[test]
    fn a_run_recorded_before_the_harness_refused_a_second_driver_is_left_to_the_terminal() {
        let fixture = fixture("one-driver");
        // A later commit on another branch: the run's commit does not hold it.
        git(&fixture.checkout, &["checkout", "--quiet", "-b", "later"]);
        fs::write(fixture.checkout.join("later"), "x").unwrap();
        git(&fixture.checkout, &["add", "later"]);
        git(&fixture.checkout, &["commit", "--quiet", "-m", "later"]);
        let later = git(&fixture.checkout, &["rev-parse", "HEAD"]);
        git(&fixture.checkout, &["checkout", "--quiet", "main"]);
        let refused = require_one_driver(&fixture.checkout, &fixture.commit, &later).unwrap_err();
        assert!(
            refused.contains(&fixture.commit) && refused.contains("at the terminal"),
            "{refused}"
        );
        assert!(!crate::commands::names_a_command(&refused), "{refused}");
        // At or after it, the run is the app's to start.
        assert!(require_one_driver(&fixture.checkout, &fixture.commit, &fixture.commit).is_ok());
        assert!(require_one_driver(&fixture.checkout, &later, &fixture.commit).is_ok());
        // A commit the history tool does not know is refused, never taken for one that holds it.
        assert!(require_one_driver(&fixture.checkout, &fixture.commit, &"0".repeat(40)).is_err());
        assert!(require_one_driver(&fixture.checkout, &fixture.commit, "HEAD").is_err());
        // The start itself refuses it, and starts nothing.
        let steering = Steering::with_path(None);
        let claim = steering.claim(&fixture.run_dir).unwrap();
        let plan = Plan {
            since: later,
            ..fixture.plan()
        };
        let refused = steering
            .start(&claim, &plan, &fixture.path("logs"), injected)
            .unwrap_err();
        assert!(refused.contains("at the terminal"), "{refused}");
        assert!(!fixture.checkout.join(".venv/seen/arguments").exists());
        // The commit the app holds runs to is the harness's own that refuses a second driver.
        let repository = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
        let subject = git(&repository, &["log", "-1", "--format=%s", ONE_DRIVER_SINCE]);
        assert!(subject.contains("a run has one driver"), "{subject}");
    }

    #[test]
    fn a_folder_name_that_could_forge_hide_or_turn_a_line_is_refused() {
        let fixture = fixture("forged");
        let plan = fixture.plan();
        for crafted in [
            "/t/a\u{2028}Account: other-team",
            "/t/a\u{2029}b",
            "/t/\u{202E}stseuqer",
            "/t/\u{2066}a\u{2069}",
            "/t/a\u{200B}b",
            "/t/a\u{FEFF}b",
            "/t/a\u{0085}b",
            "/t/a\u{00A0}b",
            "/t/a\u{0007}b",
        ] {
            assert!(!is_plain_place(Path::new(crafted)), "{crafted:?}");
            let shown = Plan {
                target: PathBuf::from(crafted),
                ..plan.clone()
            };
            assert!(confirmation(&shown).is_err(), "{crafted:?}");
        }
        // A name that is not text at all is not shown with a stand-in for what it holds.
        let bytes = std::ffi::OsStr::from_bytes(b"/t/a\xffb");
        assert!(!is_plain_place(Path::new(bytes)));
        assert!(is_plain_place(Path::new("/t/a plain name, with spaces")));
        // A run folder named so: refused where its records are read, before any dialog.
        let named = fixture.path("served/x\u{2028}Account: other-team");
        fs::create_dir_all(&named).unwrap();
        for record in [RUN_CONFIG, EVENTS, REVIEW_ROOT] {
            fs::copy(fixture.run_dir.join(record), named.join(record)).unwrap();
        }
        assert!(records(&named).is_err());
    }

    #[test]
    fn a_menu_choice_names_its_run_however_the_list_is_sorted_again() {
        let steering = Steering::with_path(None);
        let run = |name: &str| Candidate {
            run_dir: PathBuf::from("/runs").join(name),
            run_id: name.into(),
        };
        let one = steering.name_of(&run("one").run_dir);
        let two = steering.name_of(&run("two").run_dir);
        assert_ne!(one, two);
        assert_eq!(steering.name_of(&run("one").run_dir), one, "a name is kept");
        steering.offer(vec![run("one"), run("two")], vec![]);
        assert_eq!(steering.offered(one), Some(run("one")));
        // Sorted again (another run wrote an event) between the menu and the click.
        steering.offer(vec![run("two"), run("one")], vec![]);
        assert_eq!(steering.offered(one), Some(run("one")));
        assert_eq!(steering.offered(two), Some(run("two")));
        // No longer listed: refused, never taken for another run.
        steering.offer(vec![run("two")], vec![]);
        assert_eq!(steering.offered(one), None);
        assert_eq!(steering.offered(99), None);
    }

    #[test]
    fn a_record_that_is_a_pipe_is_refused_at_once_and_offers_nothing() {
        let fixture = fixture("pipe");
        let served = fixture.path("served");
        let piped = served.join("run-piped");
        fs::create_dir_all(&piped).unwrap();
        fs::copy(fixture.run_dir.join(EVENTS), piped.join(EVENTS)).unwrap();
        let fifo = std::ffi::CString::new(piped.join(RUN_CONFIG).as_os_str().as_bytes()).unwrap();
        // SAFETY: a path this test owns, as a NUL-ended string.
        assert_eq!(unsafe { libc::mkfifo(fifo.as_ptr(), 0o600) }, 0);
        let (said, heard) = mpsc::channel();
        thread::spawn(move || {
            let _ = said.send((candidates(&[served]), records(&piped)));
        });
        let (offered, read) = heard
            .recv_timeout(Duration::from_secs(10))
            .expect("reading a pipe as a record never returned");
        assert_eq!(offered.len(), 1, "only the real run: {offered:?}");
        assert!(read.unwrap_err().contains("not a file"));
    }

    /// Run in a child copy of the test binary (see below), with both credential variables set
    /// and a stand-in history tool first on its `PATH`.
    #[test]
    #[ignore = "run only in a child process, by the test below"]
    fn child_asks_the_history_tool() {
        for name in credential_variables() {
            assert_eq!(std::env::var(name).as_deref(), Ok(PLANTED));
        }
        assert!(history(Path::new("/"), &["rev-parse", "HEAD"]).is_some());
    }

    #[test]
    fn the_history_tool_gets_neither_credential_variable() {
        let dir = TestDir::new("history-environment");
        let root = fs::canonicalize(dir.path()).unwrap();
        let tool = root.join("git");
        fs::write(
            &tool,
            format!(
                "#!/bin/sh\n/usr/bin/env > '{}'\necho 0000\n",
                root.join("environment").display()
            ),
        )
        .unwrap();
        fs::set_permissions(&tool, fs::Permissions::from_mode(0o700)).unwrap();
        let mut child = Command::new(std::env::current_exe().unwrap());
        child
            .args([
                "--ignored",
                "--exact",
                "steering::tests::child_asks_the_history_tool",
                "--test-threads=1",
            ])
            .env("PATH", format!("{}:/usr/bin:/bin", root.display()));
        for name in credential_variables() {
            child.env(name, PLANTED);
        }
        let out = child.output().unwrap();
        let said = String::from_utf8_lossy(&out.stdout);
        assert!(out.status.success() && said.contains("1 passed"), "{said}");
        let environment = fs::read_to_string(root.join("environment")).unwrap();
        assert!(environment.contains("PATH="), "the stand-in ran");
        for name in credential_variables() {
            assert!(
                !environment.contains(name),
                "{name} reached the history tool"
            );
        }
        assert!(!environment.contains(PLANTED));
    }

    #[test]
    fn a_run_that_has_ended_is_not_signalled_when_stop_is_asked() {
        let fixture = fixture("ended-stop");
        let seen = stand_in(&fixture.checkout, "exit 0");
        let steering = Steering::with_path(None);
        let claim = steering.claim(&fixture.run_dir).unwrap();
        steering
            .start(&claim, &fixture.plan(), &fixture.path("logs"), injected)
            .unwrap();
        drop(claim);
        wait_for(&seen.join("done"));
        let pid = i32::try_from(steering.runs().running[&fixture.run_dir].child.id()).unwrap();
        // Wait until it has ended, without reaping it: it stays held, its pid its own.
        let deadline = Instant::now() + Duration::from_secs(20);
        loop {
            // SAFETY: asks of a child of this process, and reaps nothing (`WNOWAIT`).
            let mut info: libc::siginfo_t = unsafe { std::mem::zeroed() };
            let asked = unsafe {
                libc::waitid(
                    libc::P_PID,
                    libc::id_t::try_from(pid).unwrap(),
                    &mut info,
                    libc::WEXITED | libc::WNOHANG | libc::WNOWAIT,
                )
            };
            assert_eq!(asked, 0);
            if info.si_pid == pid {
                break;
            }
            assert!(Instant::now() < deadline, "the run never ended");
            thread::sleep(Duration::from_millis(20));
        }
        assert!(
            !steering.stop(&fixture.run_dir),
            "a run that has ended was signalled"
        );
        let ended = ended_or_gone(&steering, &fixture.run_dir);
        assert!(ended.is_none_or(|ended| !ended.stop_asked));
    }

    /// What became of a run, once it has been seen to end or is held no longer.
    fn ended_or_gone(steering: &Steering, run_dir: &Path) -> Option<Ended> {
        match steering.seen(run_dir) {
            Seen::Ended(ended) => Some(ended),
            Seen::NotHeld => None,
            Seen::Going => panic!("the run is still going"),
        }
    }

    #[test]
    fn a_run_without_a_kept_credential_is_not_started() {
        let fixture = fixture("no-credential");
        let steering = Steering::with_path(None);
        let claim = steering.claim(&fixture.run_dir).unwrap();
        let logs = fixture.path("logs");
        let refused = steering
            .start(&claim, &fixture.plan(), &logs, |_| Err(Unread::NotKept))
            .unwrap_err();
        assert!(refused.contains("Keychain"), "{refused}");
        assert!(refused.contains("Sign in"), "{refused}");
        // The question turned down is no missing token: nobody is sent to replace it.
        let turned_down = steering
            .start(&claim, &fixture.plan(), &logs, |_| {
                Err(Unread::Refused(-128))
            })
            .unwrap_err();
        assert!(!turned_down.contains("Sign in"), "{turned_down}");
        assert!(!turned_down.contains("No credential"), "{turned_down}");
        assert!(
            turned_down.contains("choose the run again"),
            "{turned_down}"
        );
        assert!(!logs.exists(), "no log is made for a start that never was");
        assert!(!fixture.checkout.join(".venv/seen/arguments").exists());
    }

    #[test]
    fn a_second_start_of_a_run_is_refused_while_the_first_is_under_way_or_going() {
        let fixture = fixture("serialised");
        let seen = stand_in(&fixture.checkout, "while :; do sleep 1; done");
        let steering = Steering::with_path(None);
        let logs = fixture.path("logs");
        let claim = steering.claim(&fixture.run_dir).unwrap();
        // While the first start is under way (the person is still being asked).
        assert!(steering
            .claim(&fixture.run_dir)
            .err()
            .unwrap()
            .contains("already under way"));
        // Another run is not held up by it.
        let other = fixture.path("served/run-other");
        drop(steering.claim(&other).unwrap());
        // A start under way for one run starts no other.
        let elsewhere = steering.claim(&other).unwrap();
        assert!(steering
            .start(&elsewhere, &fixture.plan(), &logs, injected)
            .is_err());
        drop(elsewhere);
        let started = steering
            .start(&claim, &fixture.plan(), &logs, injected)
            .unwrap();
        drop(claim);
        wait_for(&seen.join("done"));
        // While it goes, in this launch: refused before anything is read or asked.
        assert!(steering
            .claim(&fixture.run_dir)
            .err()
            .unwrap()
            .contains("still going"));
        assert!(matches!(steering.seen(&fixture.run_dir), Seen::Going));
        // Stop: only a run this launch started is signalled.
        assert!(!steering.stop(&other), "a run the app never started");
        assert!(steering.stop(&started.run_dir));
        let ended = ended(&steering, &fixture.run_dir);
        assert_eq!(ended.status.signal(), Some(libc::SIGTERM));
        assert!(ended.stop_asked);
        assert!(
            outcome(&ended).is_none(),
            "a run the app stopped says nothing more"
        );
        assert!(!steering.stop(&started.run_dir), "it is held no longer");
        assert!(matches!(steering.seen(&fixture.run_dir), Seen::NotHeld));
        // And once it has ended, the run can be started again.
        assert!(steering.claim(&fixture.run_dir).is_ok());
    }

    #[test]
    fn records_that_changed_after_the_person_was_asked_start_nothing() {
        let fixture = fixture("changed");
        let steering = Steering::with_path(None);
        let logs = fixture.path("logs");
        let plan = fixture.plan();
        let claim = steering.claim(&fixture.run_dir).unwrap();
        // The hooks folder the log names changes between the confirmation and the start.
        fixture.write_events(&[
            serde_json::json!({"kind": "os_layer_checked"}),
            fixture.install_checked("hooks-swapped"),
        ]);
        let refused = steering.start(&claim, &plan, &logs, injected).unwrap_err();
        assert!(
            refused.contains("changed while you were asked"),
            "{refused}"
        );
        // The checkout moves off the commit, or stops being clean.
        fixture.write_events(&[
            serde_json::json!({"kind": "os_layer_checked"}),
            fixture.install_checked("hooks"),
        ]);
        assert_eq!(fixture.plan(), plan);
        fs::write(fixture.checkout.join("new-file"), "x").unwrap();
        let refused = steering.start(&claim, &plan, &logs, injected).unwrap_err();
        assert!(refused.contains("not committed"), "{refused}");
        fs::remove_file(fixture.checkout.join("new-file")).unwrap();
        // The target is replaced by a folder that does not hold the commit.
        let moved = Plan {
            target: fixture.checkout.clone(),
            ..plan.clone()
        };
        assert!(steering.start(&claim, &moved, &logs, injected).is_err());
        assert!(!logs.exists(), "nothing was started, so no log was made");
        assert!(!fixture.checkout.join(".venv/seen/arguments").exists());
    }

    #[test]
    fn the_harness_s_own_refusal_is_shown_from_the_log() {
        let fixture = fixture("refusal");
        stand_in(
            &fixture.checkout,
            "echo '{\"error\": \"the harness checkout differs from the one this run recorded\", \"changed\": \"commit\"}' >&2\nexit 2",
        );
        let steering = Steering::with_path(None);
        let claim = steering.claim(&fixture.run_dir).unwrap();
        let logs = fixture.path("logs");
        steering
            .start(&claim, &fixture.plan(), &logs, injected)
            .unwrap();
        let ended = ended(&steering, &fixture.run_dir);
        assert_eq!(ended.status.code(), Some(2));
        let said = outcome(&ended).unwrap();
        assert!(said.contains("Run run-one did not go on."), "{said}");
        assert!(
            said.contains("the harness checkout differs from the one this run recorded"),
            "{said}"
        );
        assert!(said.contains(&shown(&ended.about.log)), "{said}");
        // A refusal line that names a command keeps its reason: only the command is left out,
        // and what the menu then shows of it is the same text.
        let log = fixture.path("refusal.log");
        fs::write(
            &log,
            "{\"error\": \"the history tool is too old (git 2.39); decompose it first: physgate decompose x, then ask again\"}\n",
        )
        .unwrap();
        let named = Ended {
            about: Started {
                log,
                ..ended.about.clone()
            },
            status: ended.status,
            stop_asked: false,
        };
        let said = outcome(&named).unwrap();
        assert!(!crate::commands::names_a_command(&said), "{said}");
        let note = crate::commands::COMMAND_LEFT_OUT;
        assert!(
            said.contains(&format!(
                "the history tool is too old ({note}2.39); decompose it first: {note} x, then \
                 ask again"
            )),
            "{said}"
        );
        assert!(!said.contains(crate::commands::LEFT_OUT), "{said}");
        assert_eq!(
            plain(&said),
            said,
            "the menu's own filter blanks nothing more"
        );
    }

    #[test]
    fn the_harness_s_refusals_of_a_resume_are_shown_in_its_own_words() {
        // A terminal command took the run between the app's question and its start, or the
        // token kept in the Keychain is another account's: the harness refuses the app's
        // command before it stops or writes anything, as its last line on standard error,
        // and the app says exactly that.
        let fixture = fixture("refusals");
        let second_driver = "another command is driving this run (process 4242), and a run \
                             has one driver at a time; nothing was removed, stopped or written: \
                             wait for that command to end, or stop it, then ask again";
        let other_account = "the credential is not the one account 'team-a' was recorded with \
                             (or that a person's word put in place of a refused one); a run \
                             continues on the account it started on, unless it halted on a \
                             refused credential and a person says it was replaced (resume \
                             --credential-replaced)";
        for (name, refusal) in [("second-driver", second_driver), ("account", other_account)] {
            let log = fixture.path(&format!("{name}.log"));
            let line = serde_json::json!({"error": refusal, "run_dir": fixture.run_dir});
            fs::write(&log, format!("said before\n{line}\n")).unwrap();
            let ended = Ended {
                about: Started {
                    run_dir: fixture.run_dir.clone(),
                    run_id: "run-one".into(),
                    commit: fixture.commit.clone(),
                    account: "team-a".into(),
                    log,
                },
                status: ExitStatus::from_raw(2 << 8),
                stop_asked: false,
            };
            let said = outcome(&ended).unwrap();
            assert!(
                said.contains("Run run-one did not go on."),
                "{name}: {said}"
            );
            assert!(
                said.contains(refusal),
                "{name}: not shown as the harness said it: {said}"
            );
            assert!(!said.contains(crate::commands::LEFT_OUT), "{name}: {said}");
        }
    }

    /// What is said of a run that ended with `status` after it wrote `written`.
    fn said_of(name: &str, written: &str, status: i32) -> String {
        let dir = TestDir::new(name);
        let log = dir.path().join("run.log");
        fs::write(&log, written).unwrap();
        outcome(&Ended {
            about: Started {
                run_dir: PathBuf::from("/runs/run-one"),
                run_id: "run-one".into(),
                commit: "0".repeat(40),
                account: "team-a".into(),
                log,
            },
            status: ExitStatus::from_raw(status << 8),
            stop_asked: false,
        })
        .unwrap()
    }

    #[test]
    fn a_run_that_went_on_and_stopped_is_said_to_have_stopped_where_it_did() {
        // As the harness prints an end: one object over many lines, others nested in it.
        let printed = |end: serde_json::Value| {
            let mut whole = serde_json::json!({
                "run_id": "run-one",
                "subtasks": {"sizing-000001": "merged"},
                "open_queue_items": [],
                "zz_last": [{"step": "nested"}],
            });
            for (key, value) in end.as_object().unwrap() {
                whole[key.as_str()] = value.clone();
            }
            format!(
                "{{\"os_layer\": \"sandbox\"}}\nsaid while it ran\n{}\n",
                serde_json::to_string_pretty(&whole).unwrap()
            )
        };
        let rows = [
            (
                serde_json::json!({"step": "wait"}),
                1,
                "waits for a person's decision",
            ),
            (
                serde_json::json!({"step": "waiting_for_limit", "resume_after": "2026-12-28T10:00:00Z"}),
                75,
                "resumed after 2026-12-28T10:00:00Z",
            ),
            (
                serde_json::json!({"step": "waiting_for_limit", "resume_after": null}),
                75,
                "was not given",
            ),
            (serde_json::json!({"step": "halted"}), 1, "It halted"),
            (
                serde_json::json!({"step": "escalated"}),
                1,
                "ended escalated",
            ),
            (
                serde_json::json!({"step": "escalated", "sign_offs_owed": "arm (item q-3)"}),
                1,
                "owed for arm (item q-3)",
            ),
            (serde_json::json!({"step": "unrun"}), 1, "never ran"),
            (
                serde_json::json!({"step": "incomplete"}),
                1,
                "without every module merged",
            ),
            (
                // As a run that ends owing sizing's first pass its restart prints it.
                serde_json::json!({"step": "incomplete", "complete_except": [
                    {"subtask": "sizing-000001", "role": "sizing", "restartable": true},
                    {"subtask": "arm-000001", "role": "structure", "restartable": false},
                    {"subtask": "arm-\u{202E}\n000002", "role": "structure", "restartable": true},
                ]}),
                1,
                "A person may restart sizing-000001, arm- 000002, and then resume the run.",
            ),
            (
                serde_json::json!({"step": "new\u{202E}\nstep"}),
                1,
                "calls new step",
            ),
        ];
        for (end, status, wanted) in rows {
            let said = said_of("ends", &printed(end.clone()), status);
            assert!(said.contains(wanted), "{end}: {said}");
            assert!(!said.contains("did not go on"), "{end}: {said}");
            assert!(!said.contains("no reason"), "{end}: {said}");
            assert!(!crate::commands::names_a_command(&said), "{said}");
        }
        // Where none can be restarted, no restart is offered.
        for none in [
            serde_json::json!([]),
            serde_json::json!([{"subtask": "arm-000001", "restartable": false}]),
            serde_json::json!("arm-000001"),
        ] {
            let end = serde_json::json!({"step": "incomplete", "complete_except": none});
            let said = said_of("no-restart", &printed(end), 1);
            assert!(said.contains("without every module merged"), "{said}");
            assert!(!said.contains("may restart"), "{said}");
        }
        // A run that wrote no end and no refusal is still said not to have gone on.
        let said = said_of("no-end", "{\nnot an object\n", 1);
        assert!(said.contains("did not go on") && said.contains("no reason"));
    }

    #[test]
    fn a_refusal_is_shown_with_the_values_that_hold_its_reason() {
        let token = format!("sk-ant-oat01-{}", "r".repeat(60));
        let line = serde_json::json!({
            "error": "the run may not continue",
            "requirements": "the sandbox is off;\n\n\u{202E}the network is open",
            "stderr": format!("fatal: {token}"),
            "hint": "physgate decompose x",
            "long": "y".repeat(5000),
        });
        let said = said_of("values", &format!("{line}\n"), 1);
        assert!(said.contains("the run may not continue\n"), "{said}");
        assert!(
            said.contains("requirements: the sandbox is off; the network is open\n"),
            "{said}"
        );
        assert!(said.contains("stderr: fatal: [withheld]"), "{said}");
        assert!(!said.contains("sk-ant"), "{said}");
        assert!(!crate::commands::names_a_command(&said), "{said}");
        assert!(
            said.contains("hint: "),
            "only the command is left out: {said}"
        );
        assert!(
            said.chars().count() < 2000,
            "one value cannot fill a dialog"
        );
        assert_eq!(plain(&said), said, "and the menu blanks nothing more");
    }

    /// The source of `text` with its test module left out.
    fn code(text: &str) -> &str {
        text.find("#[cfg(test)]\nmod tests")
            .map_or(text, |at| &text[..at])
    }

    #[test]
    fn no_page_can_call_anything_that_starts_or_stops_a_run() {
        // No command a page could be granted is declared where runs are started, stopped or
        // chosen: the attribute that makes one is in none of these files.
        let attribute = ["tauri", "command"].join("::");
        for source in [
            include_str!("steering.rs"),
            include_str!("run_arguments.rs"),
            include_str!("menu.rs"),
        ] {
            assert!(!code(source).contains(&attribute));
        }
        // Every command the app has is an onboarding command, as before: the handler names
        // no other module, the build grants no other command a permission, and the one
        // capability lists the same seventeen.
        let main = code(include_str!("main.rs"));
        let handler = main
            .split("generate_handler![")
            .nth(1)
            .and_then(|rest| rest.split(']').next())
            .expect("the handler's list");
        let commands: Vec<&str> = handler
            .split(',')
            .map(str::trim)
            .filter(|name| !name.is_empty())
            .collect();
        assert_eq!(commands.len(), 17, "{commands:?}");
        assert!(commands.iter().all(|name| name.starts_with("onboarding::")));
        let capability: serde_json::Value =
            serde_json::from_str(include_str!("../capabilities/onboarding.json")).unwrap();
        let granted: Vec<String> = capability["permissions"]
            .as_array()
            .unwrap()
            .iter()
            .map(|p| p.as_str().unwrap().to_string())
            .collect();
        let expected: Vec<String> = commands
            .iter()
            .map(|name| {
                format!(
                    "allow-{}",
                    name.trim_start_matches("onboarding::").replace('_', "-")
                )
            })
            .collect();
        assert_eq!(granted, expected, "the capability file grants what it did");
        assert!(capability.get("remote").is_none());
        let build = include_str!("../build.rs");
        for name in &commands {
            let bare = name.trim_start_matches("onboarding::");
            assert!(build.contains(&format!("\"{bare}\"")), "{bare}");
        }
        let listed = build
            .split(".commands(&[")
            .nth(1)
            .and_then(|rest| rest.split("])").next())
            .expect("the build's list of commands");
        assert_eq!(
            listed.matches('"').count(),
            2 * 17,
            "no command was added to the build"
        );
    }
}
