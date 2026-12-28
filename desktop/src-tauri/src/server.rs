//! Starting and stopping `physgate ui`: the operator server, run from a checkout.
//!
//! The shell runs the checkout's own entry point (`.venv/bin/physgate`), not `uv run`,
//! so starting the app never syncs dependencies and never reaches the network. It
//! always binds `127.0.0.1` on a free port the system picks, so it never collides with
//! a server someone started by hand. The server announces itself with one JSON object
//! on standard output; the shell shows the page at that object's `url`, and only if it
//! is a loopback address. Everything the server writes to standard error, its request
//! log and its refusal included, goes to a log file the menu can open.

use std::fs::{self, File};
use std::io::{BufRead, BufReader, Read};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::mpsc;
use std::thread;
use std::time::{Duration, Instant};

use serde::Deserialize;
use tauri::Url;

use crate::config::Settings;
use crate::keychain::Secret;

/// How long the server may take to announce its address before the start counts as failed.
const START_TIMEOUT: Duration = Duration::from_secs(90);

/// How long a stopping server gets to finish after an interrupt before it is killed.
const STOP_GRACE: Duration = Duration::from_secs(3);

/// The entry point inside a checkout.
pub fn entry_point(checkout: &Path) -> PathBuf {
    checkout.join(".venv/bin/physgate")
}

/// The arguments `physgate` is given: loopback, any free port, the folders named, and the
/// kit's model when it is there.
pub fn arguments(settings: &Settings) -> Vec<String> {
    arguments_in(settings, &crate::config::home())
}

/// The arguments `physgate` is given, with the kit's model looked for under `home`.
pub fn arguments_in(settings: &Settings, home: &Path) -> Vec<String> {
    let mut args: Vec<String> = ["ui", "--bind", "127.0.0.1", "--port", "0"]
        .iter()
        .map(ToString::to_string)
        .collect();
    let flags = [
        ("--root", &settings.run_folders),
        ("--held-out", &settings.held_out),
        ("--answer-key", &settings.answer_keys),
    ];
    for (flag, paths) in flags {
        for path in paths {
            args.push(flag.to_string());
            args.push(path.display().to_string());
        }
    }
    // The kit's model only when it is there and the checkout's server knows the option: a
    // server from before it refuses an option it does not know, and would not start at all.
    if let Some(kit) = kit_model(&settings.kit_model, home) {
        if knows_kit_model(&settings.checkout) {
            args.push("--kit-model".to_string());
            args.push(kit.display().to_string());
        }
    }
    // The person decisions are recorded under. Without a name the UI reads and acts on nothing.
    // One argument, `--operator=<name>`, so a name that starts with `-` is still a name.
    if let Some(name) = &settings.operator {
        args.push(format!("--operator={name}"));
    }
    args
}

/// The kit's model to pass as `--kit-model`: `configured`, read from `home` when relative, if
/// it is a plain file below `home` reached through no link. Every name on the way down from
/// `home` must be a real folder and the last a regular file; a link anywhere, a path outside
/// `home`, a `..`, or nothing there at all passes nothing. Only what each name is, never what
/// it points at, is asked, and the file is never opened.
pub fn kit_model(configured: &Path, home: &Path) -> Option<PathBuf> {
    let path = home.join(configured);
    let below = path.strip_prefix(home).ok()?;
    let mut at = home.to_path_buf();
    let mut parts = below.components().peekable();
    parts.peek()?;
    while let Some(part) = parts.next() {
        let std::path::Component::Normal(name) = part else {
            return None;
        };
        at.push(name);
        let kind = fs::symlink_metadata(&at).ok()?.file_type();
        let plain = if parts.peek().is_some() {
            kind.is_dir()
        } else {
            kind.is_file()
        };
        if !plain {
            return None;
        }
    }
    Some(path)
}

/// Whether the checkout's `physgate ui` takes `--kit-model`, read from its own source.
fn knows_kit_model(checkout: &Path) -> bool {
    fs::read_to_string(checkout.join("src/physgate/ui/cli.py"))
        .is_ok_and(|source| source.contains("\"--kit-model\""))
}

/// The variables a run reads a credential from. The server shows agent text and starts no
/// run, so it is given neither, whatever the environment the app itself was started in holds.
pub fn secret_variables() -> [&'static str; 2] {
    [
        Secret::SubscriptionToken.account(),
        Secret::ApiKey.account(),
    ]
}

/// The command that starts the server: the app's environment without the credential variables.
fn command(program: &Path, settings: &Settings) -> Command {
    let mut command = Command::new(program);
    command
        .args(arguments(settings))
        .current_dir(&settings.checkout);
    for name in secret_variables() {
        command.env_remove(name);
    }
    command
}

/// What the server prints once it listens.
#[derive(Deserialize)]
struct Announcement {
    url: String,
    /// Only when started with `--operator`: the page's address with this start's action token
    /// in its fragment (`#act=…`).
    #[serde(default)]
    operator_url: Option<String>,
}

/// The operator's address. It carries the action token, so it is held in the shell's memory
/// only: never written to a file or a log, never put on a command line or in an environment,
/// and nothing that formats it shows it.
#[derive(Clone, PartialEq, Eq)]
pub struct OperatorUrl(Url);

impl OperatorUrl {
    pub fn url(&self) -> &Url {
        &self.0
    }
}

impl std::fmt::Debug for OperatorUrl {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str("OperatorUrl([withheld])")
    }
}

/// What the server announced.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Announced {
    /// The server's address, which every page of it shares the origin of.
    pub url: Url,
    /// The operator's address, when the server was started for an operator.
    pub operator: Option<OperatorUrl>,
}

/// What the server announced, read from what it printed, if what it printed so far is
/// complete.
///
/// Refuses anything but `http://127.0.0.1:<port>/`: the shell shows the page at this
/// address, so a server that announced another host would not be shown at all. An operator
/// address must be that same address with an action token in its fragment and nothing else;
/// a refusal never quotes it.
pub fn announced(printed: &str) -> Option<Result<Announced, String>> {
    let announcement: Announcement = serde_json::from_str(printed).ok()?;
    Some(loopback_url(&announcement.url).and_then(|url| {
        let operator = match announcement.operator_url.as_deref() {
            None => None,
            Some(text) => Some(operator_url(text, &url)?),
        };
        Ok(Announced { url, operator })
    }))
}

/// The address the shell shows of an announcement, as before operators: for tests.
#[cfg(test)]
pub fn announced_url(printed: &str) -> Option<Result<Url, String>> {
    announced(printed).map(|a| a.map(|a| a.url))
}

fn operator_url(text: &str, url: &Url) -> Result<OperatorUrl, String> {
    let refused = || {
        "the server announced an operator address that is not its own page with an action \
            token; it is not shown"
            .to_string()
    };
    let parsed = Url::parse(text).map_err(|_| refused())?;
    let token = parsed.fragment().and_then(|f| f.strip_prefix("act="));
    let token_shaped = token.is_some_and(|t| {
        !t.is_empty()
            && t.chars()
                .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_')
    });
    let same_page = parsed.origin() == url.origin()
        && parsed.path() == "/"
        && parsed.query().is_none()
        && parsed.username().is_empty()
        && parsed.password().is_none();
    if same_page && token_shaped {
        Ok(OperatorUrl(parsed))
    } else {
        Err(refused())
    }
}

/// A person's name for decisions: what the server takes (`--operator`), checked here first so
/// the app can say what is wrong. Trimmed; 1 to 64 characters, every one that shows, or
/// the server would refuse to start under it. The two tables of characters can differ in the
/// newest ones ([`crate::printable::prints`]); such a name is still refused by the server.
pub fn valid_operator(name: &str) -> Result<String, String> {
    let name = name.trim();
    if name.is_empty() || name.chars().count() > 64 {
        return Err("a name of 1 to 64 printable characters".into());
    }
    if let Some(code) = crate::printable::first_hidden(name) {
        return Err(format!(
            "a name of 1 to 64 printable characters, and this one holds a character that does \
             not show ({code})"
        ));
    }
    Ok(name.to_string())
}

/// The macOS account's full name, as the system holds it: the default operator name.
pub fn account_full_name() -> Option<String> {
    // SAFETY: getpwuid returns a pointer into static storage valid until the next call;
    // the fields are copied out at once.
    unsafe {
        let entry = libc::getpwuid(libc::getuid());
        if entry.is_null() || (*entry).pw_gecos.is_null() {
            return None;
        }
        let gecos = std::ffi::CStr::from_ptr((*entry).pw_gecos).to_string_lossy();
        let name = gecos
            .split(',')
            .next()
            .unwrap_or_default()
            .trim()
            .to_string();
        valid_operator(&name).ok()
    }
}

fn loopback_url(text: &str) -> Result<Url, String> {
    let url = Url::parse(text).map_err(|e| format!("the server announced {text:?}: {e}"))?;
    let loopback = url.scheme() == "http"
        && url.host_str() == Some("127.0.0.1")
        && url.port().is_some()
        && url.path() == "/";
    if loopback {
        Ok(url)
    } else {
        Err(format!(
            "the server announced {text:?}, which is not a loopback address"
        ))
    }
}

/// Why the server refused to start: the last JSON object in its log, as it wrote it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Refusal {
    pub error: String,
    pub context: Vec<(String, String)>,
}

/// The refusal the server wrote last in its log, if there is one.
pub fn refusal_in(log: &str) -> Option<Refusal> {
    log.lines().rev().find_map(|line| {
        let value: serde_json::Value = serde_json::from_str(line.trim()).ok()?;
        let object = value.as_object()?;
        let error = object.get("error")?.as_str()?.to_string();
        let context = object
            .iter()
            .filter(|(key, _)| key.as_str() != "error")
            .map(|(key, value)| {
                let text = value
                    .as_str()
                    .map_or_else(|| value.to_string(), ToString::to_string);
                (key.clone(), text)
            })
            .collect();
        Some(Refusal { error, context })
    })
}

/// Why a start did not give an address.
#[derive(Debug)]
pub enum StartError {
    /// The checkout has no installed entry point.
    NoEntryPoint(PathBuf),
    /// The server exited before announcing itself, with its refusal if it wrote one. The rest
    /// of what it wrote is in its log, which the menu opens.
    Refused(Option<Refusal>),
    /// Something else went wrong: the program could not run, or it announced no usable address.
    Failed(String),
}

/// A running server, stopped when dropped.
///
/// While it runs, its pid and program are in a pid file. If the app is killed outright
/// (Force Quit, `kill -9`, a crash), the next start reads that file and stops the server it
/// left, so no `physgate ui` keeps serving after the app is gone.
pub struct Server {
    child: Child,
    url: Url,
    operator: Option<OperatorUrl>,
    pid_file: PathBuf,
}

impl Server {
    /// Start `physgate ui` for `settings`, writing its standard error to `log` and its pid
    /// to `pid_file`.
    pub fn start(settings: &Settings, log: &Path, pid_file: &Path) -> Result<Self, StartError> {
        let program = entry_point(&settings.checkout);
        if !program.is_file() {
            return Err(StartError::NoEntryPoint(program));
        }
        if let Some(parent) = log.parent() {
            fs::create_dir_all(parent).map_err(|e| StartError::Failed(e.to_string()))?;
        }
        let errors = File::create(log).map_err(|e| StartError::Failed(e.to_string()))?;
        let mut child = command(&program, settings)
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(errors)
            .spawn()
            .map_err(|e| StartError::Failed(format!("{} could not run: {e}", program.display())))?;
        let _ = fs::write(pid_file, format!("{}\n{}\n", child.id(), program.display()));
        let given_up = |child: &mut Child| {
            stop_child(child);
            let _ = fs::remove_file(pid_file);
        };
        let stdout = child.stdout.take().expect("standard output is piped");
        let (sender, receiver) = mpsc::channel();
        thread::spawn(move || read_announcement(stdout, &sender));
        let started = Instant::now();
        loop {
            match receiver.recv_timeout(Duration::from_millis(100)) {
                Ok(Ok(announced)) => {
                    return Ok(Self {
                        child,
                        url: announced.url,
                        operator: announced.operator,
                        pid_file: pid_file.to_path_buf(),
                    })
                }
                Ok(Err(reason)) => {
                    given_up(&mut child);
                    return Err(StartError::Failed(reason));
                }
                Err(mpsc::RecvTimeoutError::Timeout) => {}
                // Standard output closed without an address: wait for the exit below.
                Err(mpsc::RecvTimeoutError::Disconnected) => {
                    thread::sleep(Duration::from_millis(100));
                }
            }
            if let Ok(Some(_)) = child.try_wait() {
                given_up(&mut child);
                let text = fs::read_to_string(log).unwrap_or_default();
                return Err(StartError::Refused(refusal_in(&text)));
            }
            if started.elapsed() > START_TIMEOUT {
                given_up(&mut child);
                return Err(StartError::Failed(format!(
                    "the server did not announce an address within {} seconds",
                    START_TIMEOUT.as_secs()
                )));
            }
        }
    }

    pub fn url(&self) -> &Url {
        &self.url
    }

    /// The operator's address, when this server was started for one.
    pub fn operator(&self) -> Option<&OperatorUrl> {
        self.operator.as_ref()
    }

    /// Whether the server is still running.
    pub fn running(&mut self) -> bool {
        matches!(self.child.try_wait(), Ok(None))
    }
}

impl Drop for Server {
    fn drop(&mut self) {
        stop_child(&mut self.child);
        let _ = fs::remove_file(&self.pid_file);
    }
}

/// Stop a server an earlier run of the app left behind, if `pid_file` names one. Returns its
/// pid if one was stopped.
///
/// It is stopped only if that pid is still a `physgate ui` of the program the file names,
/// read from the process table, so a pid the system has since given to anything else is
/// left alone. The file is removed either way.
pub fn reap(pid_file: &Path) -> Option<i32> {
    let text = fs::read_to_string(pid_file).ok()?;
    let _ = fs::remove_file(pid_file);
    let mut lines = text.lines();
    let pid: i32 = lines.next()?.trim().parse().ok().filter(|p| *p > 1)?;
    let program = lines.next()?.trim().to_string();
    let command = Command::new("/bin/ps")
        .args(["-o", "command=", "-p", &pid.to_string()])
        .output()
        .ok()
        .filter(|out| out.status.success())
        .map(|out| String::from_utf8_lossy(&out.stdout).into_owned())?;
    let ours = !program.is_empty()
        && command.contains(&program)
        && command.split_whitespace().any(|word| word == "ui");
    if !ours {
        return None;
    }
    let alive = || {
        // SAFETY: signal 0 only asks whether the process exists.
        unsafe { libc::kill(pid, 0) == 0 }
    };
    // SAFETY: a pid checked above to be a `physgate ui` of the recorded program.
    unsafe {
        libc::kill(pid, libc::SIGINT);
    }
    let deadline = Instant::now() + STOP_GRACE;
    while alive() && Instant::now() < deadline {
        thread::sleep(Duration::from_millis(50));
    }
    if alive() {
        // SAFETY: as above.
        unsafe {
            libc::kill(pid, libc::SIGKILL);
        }
    }
    Some(pid)
}

/// The announcement in `printed`, once it is complete; `printed` is then emptied, since what
/// was printed holds the action token and is kept no longer than it takes to read it.
fn take_announcement(printed: &mut String) -> Option<Result<Announced, String>> {
    let result = announced(printed)?;
    printed.clear();
    Some(result)
}

/// Read standard output until it holds a complete announcement, then keep draining it.
fn read_announcement(stdout: impl Read, sender: &mpsc::Sender<Result<Announced, String>>) {
    let mut reader = BufReader::new(stdout);
    let mut printed = String::new();
    let mut done = false;
    let mut line = String::new();
    while matches!(reader.read_line(&mut line), Ok(n) if n > 0) {
        if !done {
            printed.push_str(&line);
            if let Some(result) = take_announcement(&mut printed) {
                done = true;
                let _ = sender.send(result);
            }
        }
        line.clear();
    }
}

/// Interrupt the server the way Ctrl-C would, so it closes its socket; kill it if it lingers.
fn stop_child(child: &mut Child) {
    if !matches!(child.try_wait(), Ok(None)) {
        return;
    }
    if let Ok(pid) = i32::try_from(child.id()) {
        // SAFETY: `kill` with a pid this process spawned and has not yet reaped.
        unsafe {
            libc::kill(pid, libc::SIGINT);
        }
    }
    let deadline = Instant::now() + STOP_GRACE;
    while Instant::now() < deadline {
        if !matches!(child.try_wait(), Ok(None)) {
            return;
        }
        thread::sleep(Duration::from_millis(50));
    }
    let _ = child.kill();
    let _ = child.wait();
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testdir::TestDir;
    use std::os::unix::fs::PermissionsExt;

    #[test]
    fn the_server_is_always_asked_for_loopback_and_a_free_port() {
        let settings = Settings {
            run_folders: vec![PathBuf::from("/runs/a"), PathBuf::from("/runs b")],
            held_out: vec![PathBuf::from("/held")],
            answer_keys: vec![PathBuf::from("/keys")],
            ..Settings::default()
        };
        let home = TestDir::new("no-kit");
        assert_eq!(
            arguments_in(&settings, home.path()),
            [
                "ui",
                "--bind",
                "127.0.0.1",
                "--port",
                "0",
                "--root",
                "/runs/a",
                "--root",
                "/runs b",
                "--held-out",
                "/held",
                "--answer-key",
                "/keys"
            ]
        );
    }

    /// A home folder with the kit's model where the settings look for it by default, and a
    /// checkout whose server takes `--kit-model`.
    fn home_with_kit(name: &str) -> (TestDir, PathBuf, Settings) {
        let home = TestDir::new(name);
        let kit = home.path().join(crate::config::KIT_MODEL);
        fs::create_dir_all(kit.parent().unwrap()).unwrap();
        fs::write(&kit, b"glTF").unwrap();
        let checkout = home.path().join("checkout");
        fs::create_dir_all(checkout.join("src/physgate/ui")).unwrap();
        fs::write(
            checkout.join("src/physgate/ui/cli.py"),
            "parser.add_argument(\n    \"--kit-model\",\n)\n",
        )
        .unwrap();
        let settings = Settings {
            checkout,
            kit_model: PathBuf::from(crate::config::KIT_MODEL),
            ..Settings::default()
        };
        (home, kit, settings)
    }

    fn kit_argument(args: &[String]) -> Option<&str> {
        let at = args.iter().position(|a| a == "--kit-model")?;
        Some(args[at + 1].as_str())
    }

    #[test]
    fn the_kit_model_is_passed_when_it_is_a_plain_file_under_home() {
        let (home, kit, mut settings) = home_with_kit("kit-present");
        let args = arguments_in(&settings, home.path());
        assert_eq!(
            kit_argument(&args),
            Some(kit.display().to_string().as_str())
        );
        settings.kit_model.clone_from(&kit);
        assert_eq!(kit_model(&settings.kit_model, home.path()), Some(kit));
        // A server from before the option is not given it: it would refuse to start.
        fs::write(settings.checkout.join("src/physgate/ui/cli.py"), "").unwrap();
        assert_eq!(kit_argument(&arguments_in(&settings, home.path())), None);
    }

    #[test]
    fn nothing_is_passed_when_the_kit_model_is_absent() {
        let (home, kit, settings) = home_with_kit("kit-absent");
        fs::remove_file(&kit).unwrap();
        assert_eq!(kit_model(&settings.kit_model, home.path()), None);
        assert_eq!(kit_argument(&arguments_in(&settings, home.path())), None);
        let empty = TestDir::new("kit-absent-folder");
        assert_eq!(kit_model(&settings.kit_model, empty.path()), None);
        assert_eq!(kit_model(Path::new(""), home.path()), None, "home itself");
        // A folder where the file should be is not a file.
        fs::create_dir(&kit).unwrap();
        assert_eq!(kit_model(&settings.kit_model, home.path()), None);
    }

    #[test]
    fn a_kit_model_reached_through_a_link_is_refused() {
        let (home, kit, settings) = home_with_kit("kit-linked");
        let elsewhere = TestDir::new("kit-linked-elsewhere");
        let real = elsewhere.path().join("real.glb");
        fs::write(&real, b"glTF").unwrap();
        // The file itself a link to a real file.
        fs::remove_file(&kit).unwrap();
        std::os::unix::fs::symlink(&real, &kit).unwrap();
        assert_eq!(kit_model(&settings.kit_model, home.path()), None);
        assert_eq!(kit_argument(&arguments_in(&settings, home.path())), None);
        // A folder on the way a link to a folder that holds the file.
        let assets = home.path().join("physgate-assets");
        fs::remove_dir_all(&assets).unwrap();
        fs::create_dir_all(elsewhere.path().join("assets/pololu")).unwrap();
        fs::write(
            elsewhere
                .path()
                .join("assets/pololu/balboa-balancing-robot-kit.glb"),
            b"glTF",
        )
        .unwrap();
        std::os::unix::fs::symlink(elsewhere.path().join("assets"), &assets).unwrap();
        assert!(kit.is_file(), "the link does reach a file");
        assert_eq!(kit_model(&settings.kit_model, home.path()), None);
        assert_eq!(kit_argument(&arguments_in(&settings, home.path())), None);
        // Nor out of home by spelling: a path outside it, or one climbing out with `..`.
        assert_eq!(kit_model(&real, home.path()), None);
        let climbing = Path::new("..").join(elsewhere.path().file_name().unwrap());
        assert_eq!(kit_model(&climbing.join("real.glb"), home.path()), None);
    }

    #[test]
    fn the_announcement_is_read_once_it_is_complete() {
        let printed = "{\n \"refused\": [],\n \"roots\": [\"/r\"],\n";
        assert!(announced_url(printed).is_none(), "not complete yet");
        let printed = format!("{printed} \"url\": \"http://127.0.0.1:52011/\"\n}}\n");
        let url = announced_url(&printed).unwrap().unwrap();
        assert_eq!(url.as_str(), "http://127.0.0.1:52011/");
    }

    #[test]
    fn an_announced_address_off_loopback_is_refused() {
        for url in [
            "http://0.0.0.0:8765/",
            "http://localhost:8765/",
            "http://192.168.1.2:8765/",
            "https://127.0.0.1:8765/",
            "http://127.0.0.1/",
            "http://127.0.0.1:8765/elsewhere",
            "http://[::1]:8765/",
        ] {
            let printed = format!("{{\"url\": \"{url}\"}}");
            assert!(announced_url(&printed).unwrap().is_err(), "{url} accepted");
        }
    }

    #[test]
    fn the_refusal_is_the_last_json_object_in_the_log() {
        let log = "Traceback? no\n\
            {\"error\": \"an older one\"}\n\
            {\"error\": \"the UI build is stale; build it with scripts/build-ui.sh\", \"ui\": \"/c/ui\"}\n";
        let refusal = refusal_in(log).unwrap();
        assert!(refusal.error.contains("scripts/build-ui.sh"));
        assert_eq!(
            refusal.context,
            vec![("ui".to_string(), "/c/ui".to_string())]
        );
        assert!(refusal_in("127.0.0.1 - - \"GET / HTTP/1.1\" 200 -\n").is_none());
    }

    /// A made-up action token, put together so that no scanner takes it for a real one.
    fn made_up_token() -> String {
        "MadeUpToken-".to_owned() + &"x".repeat(32)
    }

    /// The start-up line `physgate ui --operator` prints: indented, keys sorted.
    fn printed_for_operator(port: u16, token: &str) -> String {
        format!(
            "{{\n \"operator\": \"Ada Lovelace\",\n \"operator_url\": \"http://127.0.0.1:{port}/#act={token}\",\n \"refused\": [],\n \"roots\": [\"/r\"],\n \"url\": \"http://127.0.0.1:{port}/\"\n}}\n"
        )
    }

    #[test]
    fn a_name_holding_a_character_that_does_not_show_is_refused_and_the_character_named() {
        // The server holds a name to what prints: one it would refuse is not taken here.
        for (name, code) in [
            ("Ada\u{200C}Lovelace", "U+200C"),
            ("Ada\u{200D}Lovelace", "U+200D"),
            ("Ada\u{AD}Lovelace", "U+00AD"),
            ("Ada\u{202E}Lovelace", "U+202E"),
            ("Ada\u{A0}Lovelace", "U+00A0"),
            ("Ada\tLovelace", "U+0009"),
        ] {
            let why = valid_operator(name).unwrap_err();
            assert!(why.contains(code), "{why}");
        }
        for name in [
            "Ada Lovelace",
            "Åse Ødegård",
            "O'Brien",
            "محمد",
            "Jose\u{301}",
        ] {
            assert_eq!(valid_operator(name).as_deref(), Ok(name));
        }
    }

    #[test]
    fn an_empty_or_blank_name_is_refused_and_a_name_is_trimmed() {
        for bad in ["", "   ", "\t", "a\nb", &"x".repeat(65)] {
            assert!(valid_operator(bad).is_err(), "{bad:?}");
        }
        assert_eq!(valid_operator("  Ada Lovelace "), Ok("Ada Lovelace".into()));
        assert_eq!(valid_operator(&"x".repeat(64)), Ok("x".repeat(64)));
    }

    #[test]
    fn what_was_printed_is_emptied_once_the_announcement_is_read() {
        let token = made_up_token();
        let line = printed_for_operator(52011, &token);
        let (head, rest) = line.split_at(line.len() / 2);
        let mut printed = head.to_string();
        assert!(
            take_announcement(&mut printed).is_none(),
            "not complete yet"
        );
        assert!(!printed.is_empty(), "kept while incomplete");
        printed.push_str(rest);
        assert!(take_announcement(&mut printed).is_some());
        assert!(
            printed.is_empty(),
            "the token is not kept in what was printed"
        );
    }

    #[test]
    fn the_operators_address_is_taken_from_the_line_exactly() {
        let token = made_up_token();
        let said = announced(&printed_for_operator(52011, &token))
            .unwrap()
            .unwrap();
        assert_eq!(said.url.as_str(), "http://127.0.0.1:52011/");
        let operator = said.operator.expect("the operator's address");
        assert_eq!(
            operator.url().as_str(),
            format!("http://127.0.0.1:52011/#act={token}")
        );
        // Its own origin: the gate already trusts it once the server's address is trusted.
        assert_eq!(operator.url().origin(), said.url.origin());
        // Without --operator there is none.
        let plain = announced("{\"url\": \"http://127.0.0.1:52011/\"}")
            .unwrap()
            .unwrap();
        assert!(plain.operator.is_none());
    }

    #[test]
    fn an_operator_address_that_is_not_the_servers_page_with_a_token_is_refused_unquoted() {
        let token = made_up_token();
        for bad in [
            format!("http://127.0.0.1:52012/#act={token}"),
            format!("http://localhost:52011/#act={token}"),
            format!("http://127.0.0.1:52011/other#act={token}"),
            format!("http://127.0.0.1:52011/?x=1#act={token}"),
            format!("http://127.0.0.1:52011/#token={token}"),
            "http://127.0.0.1:52011/#act=".to_string(),
            format!("http://127.0.0.1:52011/#act={token}%20x"),
            format!("not a url {token}"),
        ] {
            let printed = format!(
                "{{\"url\": \"http://127.0.0.1:52011/\", \"operator_url\": {}}}",
                serde_json::to_string(&bad).unwrap()
            );
            let refused = announced(&printed).unwrap().unwrap_err();
            assert!(
                !refused.contains(&token),
                "the refusal quoted the token: {refused}"
            );
            let shown = format!("{:?}", StartError::Failed(refused));
            assert!(!shown.contains(&token));
        }
    }

    #[test]
    fn the_token_reaches_no_file_and_no_log() {
        let dir = crate::testdir::TestDir::new("token-files");
        let token = made_up_token();
        let bin = dir.path().join("checkout/.venv/bin");
        fs::create_dir_all(&bin).unwrap();
        let program = bin.join("physgate");
        let printed = printed_for_operator(5555, &token).replace('"', "\\\"");
        fs::write(
            &program,
            format!(
                "#!/bin/sh\necho 'a request log line' >&2\nprintf \"{}\" \nwhile :; do sleep 1; done\n",
                printed.replace('\n', "\\n")
            ),
        )
        .unwrap();
        fs::set_permissions(&program, fs::Permissions::from_mode(0o700)).unwrap();
        let settings = Settings {
            checkout: dir.path().join("checkout"),
            run_folders: vec![dir.path().to_path_buf()],
            operator: Some("Ada Lovelace".into()),
            ..Settings::default()
        };
        let log = dir.path().join("server.log");
        let pid_file = dir.path().join("server.pid");
        let server = Server::start(&settings, &log, &pid_file).unwrap();
        let operator = server.operator().expect("the operator's address").clone();
        assert!(operator.url().as_str().ends_with(&token));
        // Whatever formats it shows nothing of it, and its loggable form withholds it.
        assert!(!format!("{operator:?}").contains(&token));
        let logged = crate::navigation::loggable(operator.url());
        assert!(!logged.contains(&token), "{logged}");
        assert!(logged.ends_with("#act=[withheld]"));
        // The command line holds the name, not the token.
        assert!(!arguments(&settings).iter().any(|a| a.contains(&token)));
        drop(server);
        // No file the shell wrote holds it: the server's log, its pid file, anything else.
        let mut files = 0;
        for entry in fs::read_dir(dir.path()).unwrap().flatten() {
            if entry.path().is_file() {
                files += 1;
                let bytes = fs::read(entry.path()).unwrap();
                assert!(
                    !String::from_utf8_lossy(&bytes).contains(&token),
                    "{} holds the token",
                    entry.path().display()
                );
            }
        }
        assert!(files >= 1, "the server's log was written");
    }

    fn stand_in_server(dir: &Path) -> PathBuf {
        let bin = dir.join("checkout/.venv/bin");
        fs::create_dir_all(&bin).unwrap();
        let program = bin.join("physgate");
        fs::write(
            &program,
            "#!/bin/sh\nprintf '{\"url\": \"http://127.0.0.1:5555/\"}\\n'\nwhile :; do sleep 1; done\n",
        )
        .unwrap();
        fs::set_permissions(&program, fs::Permissions::from_mode(0o700)).unwrap();
        program
    }

    fn alive(pid: i32) -> bool {
        // SAFETY: signal 0 only asks whether the process exists.
        unsafe { libc::kill(pid, 0) == 0 }
    }

    #[test]
    fn a_running_server_has_a_pid_file_that_goes_with_it() {
        let dir = crate::testdir::TestDir::new("pid-file");
        stand_in_server(dir.path());
        let settings = Settings {
            checkout: dir.path().join("checkout"),
            run_folders: vec![dir.path().to_path_buf()],
            ..Settings::default()
        };
        let pid_file = dir.path().join("server.pid");
        let server = Server::start(&settings, &dir.path().join("server.log"), &pid_file).unwrap();
        let text = fs::read_to_string(&pid_file).unwrap();
        let pid: i32 = text.lines().next().unwrap().parse().unwrap();
        assert!(text.contains(".venv/bin/physgate"));
        assert!(alive(pid));
        drop(server);
        assert!(!pid_file.exists(), "removed when the server stops");
    }

    #[test]
    fn a_server_left_by_a_killed_app_is_stopped_at_the_next_start() {
        let dir = crate::testdir::TestDir::new("reap");
        let program = stand_in_server(dir.path());
        // The server as a killed app would leave it: running, with only the pid file to find it.
        let mut left = Command::new(&program)
            .args(["ui", "--bind", "127.0.0.1"])
            .stdout(Stdio::null())
            .spawn()
            .unwrap();
        let pid = i32::try_from(left.id()).unwrap();
        let pid_file = dir.path().join("server.pid");
        fs::write(&pid_file, format!("{pid}\n{}\n", program.display())).unwrap();
        thread::sleep(Duration::from_millis(200));
        assert_eq!(reap(&pid_file), Some(pid));
        let deadline = Instant::now() + Duration::from_secs(5);
        while matches!(left.try_wait(), Ok(None)) && Instant::now() < deadline {
            thread::sleep(Duration::from_millis(50));
        }
        assert!(
            left.try_wait().unwrap().is_some(),
            "the left-over server was stopped"
        );
        assert!(!pid_file.exists());
    }

    #[test]
    fn a_pid_now_held_by_something_else_is_left_alone() {
        let dir = crate::testdir::TestDir::new("reap-other");
        let program = stand_in_server(dir.path());
        let mut other = Command::new("/bin/sleep").arg("30").spawn().unwrap();
        let pid = i32::try_from(other.id()).unwrap();
        let pid_file = dir.path().join("server.pid");
        fs::write(&pid_file, format!("{pid}\n{}\n", program.display())).unwrap();
        assert_eq!(reap(&pid_file), None);
        assert!(alive(pid), "not ours, not stopped");
        assert!(!pid_file.exists());
        let _ = other.kill();
        let _ = other.wait();
        fs::write(&pid_file, "not a pid\n").unwrap();
        assert_eq!(reap(&pid_file), None);
        assert_eq!(reap(&dir.path().join("absent.pid")), None);
    }

    #[test]
    fn the_servers_command_drops_both_credential_variables() {
        let command = command(Path::new("/c/.venv/bin/physgate"), &Settings::default());
        let dropped: Vec<&std::ffi::OsStr> = command
            .get_envs()
            .filter(|(_, value)| value.is_none())
            .map(|(name, _)| name)
            .collect();
        assert_eq!(dropped, ["ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"]);
        assert_eq!(
            command.get_envs().count(),
            2,
            "nothing is added to the server's environment"
        );
    }

    /// A stand-in server that writes its whole environment to `environment` in `dir` before it
    /// announces itself.
    fn stand_in_server_that_records_its_environment(dir: &Path) -> PathBuf {
        let program = stand_in_server(dir);
        let record = dir.join("environment");
        fs::write(
            &program,
            format!(
                "#!/bin/sh\n/usr/bin/env > '{}'\nprintf '{{\"url\": \"http://127.0.0.1:5555/\"}}\\n'\nwhile :; do sleep 1; done\n",
                record.display()
            ),
        )
        .unwrap();
        record
    }

    /// What the test below puts in the app's environment: made up, in no credential's shape.
    const PLANTED: &str = "made-up-value-planted-by-a-test";

    /// Run in a child copy of the test binary (see below), whose environment holds both
    /// variables: the shared test process's own environment is never changed.
    #[test]
    #[ignore = "run only in a child process, by the test below"]
    fn child_starts_a_server_with_both_variables_set() {
        for name in secret_variables() {
            assert_eq!(
                std::env::var(name).as_deref(),
                Ok(PLANTED),
                "{name} is not in this process's environment, so the row would prove nothing"
            );
        }
        let dir = crate::testdir::TestDir::new("server-environment");
        let record = stand_in_server_that_records_its_environment(dir.path());
        let settings = Settings {
            checkout: dir.path().join("checkout"),
            run_folders: vec![dir.path().to_path_buf()],
            ..Settings::default()
        };
        let server = Server::start(
            &settings,
            &dir.path().join("server.log"),
            &dir.path().join("server.pid"),
        )
        .unwrap();
        let environment = fs::read_to_string(&record).unwrap();
        drop(server);
        assert!(
            environment.lines().any(|line| line.starts_with("PATH=")),
            "the server kept the rest of the environment: {environment}"
        );
        for name in secret_variables() {
            assert!(
                !environment.contains(name),
                "{name} reached the server's environment"
            );
        }
        assert!(!environment.contains(PLANTED));
    }

    #[test]
    fn a_credential_in_the_apps_environment_never_reaches_the_server() {
        let mut child = Command::new(std::env::current_exe().unwrap());
        child.args([
            "--ignored",
            "--exact",
            "server::tests::child_starts_a_server_with_both_variables_set",
            "--test-threads=1",
        ]);
        for name in secret_variables() {
            child.env(name, PLANTED);
        }
        let out = child.output().unwrap();
        let said = String::from_utf8_lossy(&out.stdout);
        assert!(
            out.status.success() && said.contains("1 passed"),
            "the server was given a credential variable: {:?}\n{said}",
            out.status
        );
    }

    #[test]
    fn a_checkout_without_an_environment_is_named() {
        let settings = Settings {
            checkout: PathBuf::from("/nowhere/at/all"),
            run_folders: vec![PathBuf::from("/runs")],
            ..Settings::default()
        };
        let log = std::env::temp_dir().join("physgate-desktop-test-unused.log");
        match Server::start(&settings, &log, &log.with_extension("pid")) {
            Err(StartError::NoEntryPoint(path)) => {
                assert_eq!(path, PathBuf::from("/nowhere/at/all/.venv/bin/physgate"));
            }
            _ => panic!("expected the missing entry point to be named"),
        }
    }
}
