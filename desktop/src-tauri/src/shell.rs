//! The shell's state and its one routine: (re)start the server and show what it serves.

use std::fs;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, MutexGuard};
use std::thread;
use std::time::Duration;

use tauri::{AppHandle, Manager, Url, WebviewWindow};

use crate::checkout::{self, Stamp, Worktree};
use crate::config::{Paths, Settings};
use crate::navigation::Gate;
use crate::runs;
use crate::server::{self, Server};
use crate::status::Status;
use crate::tour;

/// How often the watcher looks at the build stamp and the server.
const WATCH_EVERY: Duration = Duration::from_millis(750);

pub struct Shell {
    pub paths: Paths,
    /// Where the window may go; shared with the webview's navigation check.
    gate: Arc<Gate>,
    state: Mutex<State>,
    /// Held for the whole of a restart, so two never interleave.
    restarting: Mutex<()>,
    /// Whose turn the window is: a start under way yields to a page the person asked for since.
    turns: Turns,
    /// The app's own page last shown, without its one-use value, so a reload can show it again.
    shown: Mutex<Option<Url>>,
    /// Whether this launch has said that the UI is read-only for want of an operator's name.
    told_read_only: std::sync::atomic::AtomicBool,
    /// Where a tour's findings go, when the app was started to take one.
    tour: Option<PathBuf>,
}

struct State {
    settings: Settings,
    server: Option<Server>,
    worktrees: Vec<Worktree>,
    /// The build stamp the running server (or the last refusal) saw.
    stamp: Option<Stamp>,
}

/// Counts the pages a person asked for from the menu. A start notes the count when it begins,
/// and shows nothing once the count has moved on.
#[derive(Default)]
struct Turns(Mutex<u64>);

impl Turns {
    fn count(&self) -> MutexGuard<'_, u64> {
        self.0
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
    }

    fn now(&self) -> u64 {
        *self.count()
    }

    /// A person asked for a page: every start under way is behind from here on.
    fn take(&self) {
        *self.count() += 1;
    }

    /// Do `act` if `turn` is still the latest, with no other taken until it is done; `None` if
    /// it is not. `act` must wait for nothing: the main thread takes turns.
    fn within<T>(&self, turn: u64, act: impl FnOnce() -> T) -> Option<T> {
        let count = self.count();
        (*count == turn).then(act)
    }
}

/// What the watcher finds at one look.
enum Look {
    Nothing,
    /// A UI build of the served checkout finished.
    Rebuilt,
    /// The server stopped by itself.
    Stopped(Box<Server>),
}

impl Shell {
    pub fn new(paths: Paths, tour: Option<PathBuf>) -> Self {
        let settings = Settings::load(&paths.settings()).unwrap_or_default();
        let worktrees = checkout::worktrees(&settings.checkout);
        Self {
            paths,
            gate: Arc::new(Gate::default()),
            state: Mutex::new(State {
                settings,
                server: None,
                worktrees,
                stamp: None,
            }),
            restarting: Mutex::new(()),
            turns: Turns::default(),
            shown: Mutex::new(None),
            told_read_only: std::sync::atomic::AtomicBool::new(false),
            tour,
        }
    }

    fn state(&self) -> MutexGuard<'_, State> {
        self.state
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
    }

    pub fn gate(&self) -> Arc<Gate> {
        Arc::clone(&self.gate)
    }

    /// Send the window to one of the app's own pages, with the ticket that lets it in.
    pub fn go(&self, window: &WebviewWindow, url: &Url) {
        self.send(url, sent_to(window));
    }

    /// Hand `navigate` the address of one of the app's own pages, with the ticket that lets the
    /// window in, and keep the page as the one shown.
    fn send(&self, url: &Url, navigate: impl FnOnce(Url)) {
        *self
            .shown
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner) = Some(url.clone());
        navigate(self.gate.issue(url));
    }

    /// The same for a start begun at `turn`, which shows nothing once the person asked for
    /// another page since. Whether the page was shown.
    fn send_at(&self, turn: u64, url: &Url, navigate: impl FnOnce(Url)) -> bool {
        self.turns
            .within(turn, || self.send(url, navigate))
            .is_some()
    }

    /// Stop the server for a start begun at `turn`, unless the person asked for another page
    /// since: then nothing is stopped, and the log says the start was left. Whether it goes on.
    fn make_way(&self, turn: u64) -> bool {
        if self.turns.within(turn, || ()).is_none() {
            self.note(LEFT_BEHIND);
            return false;
        }
        self.stop_server();
        true
    }

    /// Once a launch, when the UI opens read-only for want of a name, say so and how to set one.
    fn say_read_only(&self, app: &AppHandle) {
        if self
            .told_read_only
            .swap(true, std::sync::atomic::Ordering::SeqCst)
        {
            return;
        }
        self.note("no operator name is set: the UI is read-only; said how to set one");
        let app = app.clone();
        thread::spawn(move || {
            use tauri_plugin_dialog::{DialogExt, MessageDialogButtons, MessageDialogKind};
            let set = app
                .dialog()
                .message(crate::commands::plain(READ_ONLY_NOTICE))
                .title(crate::commands::plain("The operator UI is read-only"))
                .kind(MessageDialogKind::Info)
                .buttons(MessageDialogButtons::OkCancelCustom(
                    "Set a Name…".into(),
                    "Stay Read-Only".into(),
                ))
                .blocking_show();
            if set {
                app.state::<Shell>().onboard(&app, "operator");
            }
        });
    }

    /// Reload what the window shows: the server's page as it is, or the app's own page again
    /// through a fresh ticket (its old one is used up, so a plain reload would be refused).
    pub fn reload(&self, app: &AppHandle, window: &WebviewWindow) {
        let Ok(current) = window.url() else {
            return;
        };
        let shown = self
            .shown
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
            .clone();
        let operator = self
            .state()
            .server
            .as_ref()
            .is_some_and(|server| server.operator().is_some());
        match reload_target(&current, shown.as_ref(), operator) {
            Reload::ShowAgain(page) => self.go(window, &page),
            Reload::Page => {
                let _ = window.eval("window.location.reload()");
            }
            Reload::Restart => {
                // The page keeps the action token in memory only, and opening the operator's
                // address again from the page would only change its fragment: no load, and the
                // token back in the address. A restart is a real load, from the app's own
                // page, with a new server's token, taken once and cleared by the page.
                let app = app.clone();
                thread::spawn(move || app.state::<Shell>().restart(&app));
            }
            Reload::Nothing => {}
        }
    }

    /// Show the onboarding page at a step (`intro` or `engine`), with the server stopped, and
    /// any start under way left behind: it shows nothing over this page when it is done.
    pub fn onboard(&self, app: &AppHandle, step: &str) {
        if let Some(window) = app.get_webview_window("main") {
            self.turns.take();
            self.stop_server();
            self.go(&window, &crate::onboarding::page(step));
        }
    }

    pub fn tour(&self) -> Option<&PathBuf> {
        self.tour.as_ref()
    }

    pub fn settings(&self) -> Settings {
        self.state().settings.clone()
    }

    pub fn worktrees(&self) -> Vec<Worktree> {
        self.state().worktrees.clone()
    }

    /// Change the settings as the file has them now, save them, and list the worktrees again.
    ///
    /// The file is read first, so an edit made in it by hand is kept. One that does not read is
    /// left as it is, and nothing is changed: writing over it would lose what it holds.
    pub fn change_settings(&self, change: impl FnOnce(&mut Settings)) -> Result<(), String> {
        let mut state = self.state();
        let path = self.paths.settings();
        let mut settings = if matches!(path.try_exists(), Ok(false)) {
            state.settings.clone()
        } else {
            Settings::load(&path).map_err(|e| {
                format!(
                    "{e}. Nothing was changed. Put the file right first: choose physgate → Open \
                     Settings File."
                )
            })?
        };
        change(&mut settings);
        settings
            .save(&path)
            .map_err(|e| format!("the settings could not be saved: {e}"))?;
        if settings.checkout != state.settings.checkout {
            // Its build is no news: the watcher compares with this checkout's own from here on.
            state.stamp = checkout::build_stamp(&settings.checkout);
        }
        state.worktrees = checkout::worktrees(&settings.checkout);
        state.settings = settings;
        Ok(())
    }

    /// Make sure the settings file exists, so it can be opened for editing.
    pub fn settings_file(&self) -> PathBuf {
        let path = self.paths.settings();
        if !path.exists() {
            let _ = self.state().settings.save(&path);
        }
        path
    }

    /// Append a line to the shell's log.
    pub fn note(&self, line: &str) {
        crate::config::note(&self.paths, line);
    }

    pub fn stop_server(&self) {
        self.gate.serve(None);
        let server = self.state().server.take();
        drop(server);
    }

    /// Keep the view the window shows, so a relaunch after an update opens on it again.
    pub fn remember_view(&self, app: &AppHandle) {
        if let Some(window) = app.get_webview_window("main") {
            if let Some(fragment) = rememberable(self.server_fragment(&window)) {
                let _ = fs::write(self.paths.root().join("view.txt"), fragment);
            }
        }
    }

    fn take_remembered_view(&self) -> Option<String> {
        let path = self.paths.root().join("view.txt");
        let view = fs::read_to_string(&path).ok();
        let _ = fs::remove_file(path);
        view
    }

    /// The fragment of the operator UI's page the window shows now, if it shows one.
    fn server_fragment(&self, window: &WebviewWindow) -> Option<String> {
        let url = window.url().ok()?;
        let origin = self.gate.origin()?;
        (url.origin().ascii_serialization() == origin)
            .then(|| url.fragment().map(ToString::to_string))
            .flatten()
    }

    /// Stop any server, read the settings again, start a server and show it, or show why not.
    ///
    /// Blocks while the server starts, so it runs on a thread of its own, never the main one.
    ///
    /// A page the person asks for meanwhile (the engine step, the intro, the operator's name)
    /// stays: this start then ends without showing anything.
    pub fn restart(&self, app: &AppHandle) {
        let turn = self.turns.now();
        let _one_at_a_time = self
            .restarting
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        let Some(window) = app.get_webview_window("main") else {
            return;
        };
        let view = self
            .server_fragment(&window)
            .or_else(|| self.take_remembered_view());
        if !self.make_way(turn) {
            return;
        }

        let mut settings = match self.settings_for_a_start() {
            Ok(settings) => settings,
            Err(problem) => {
                let status = Status::from_start_error(
                    &server::StartError::Failed(problem),
                    &self.settings().checkout,
                );
                self.send_at(turn, &status.url(), sent_to(&window));
                return;
            }
        };
        // With no run folder set, the default root is served: no folder is ever picked.
        let root = runs::default_root(&self.paths);
        if runs::with_default(&mut settings, &root) {
            if let Err(problem) = settings.save(&self.paths.settings()) {
                self.note(&format!("the settings could not be saved: {problem}"));
            }
        }
        {
            let mut state = self.state();
            state.worktrees = checkout::worktrees(&settings.checkout);
            state.settings = settings.clone();
            state.stamp = checkout::build_stamp(&settings.checkout);
        }
        crate::menu::refresh(app);

        match opening(&settings, &root, |line| self.note(line)) {
            Opening::Onboarding(step) => {
                self.send_at(turn, &crate::onboarding::page(step), sent_to(&window));
                return;
            }
            Opening::Page(status) => {
                self.send_at(turn, &status.url(), sent_to(&window));
                return;
            }
            Opening::Serve => {}
        }
        let starting = Status::starting(&settings.checkout);
        if !self.send_at(turn, &starting.url(), sent_to(&window)) {
            return self.note(LEFT_BEHIND);
        }
        self.note(&format!(
            "starting the server from {}",
            settings.checkout.display()
        ));
        self.serve(app, &window, &settings, view.as_deref(), turn);
    }

    /// The settings a start reads. When the file does not read, the build there is now is still
    /// noted as seen, or the watcher would take it for a new one at every look and start again.
    fn settings_for_a_start(&self) -> Result<Settings, String> {
        Settings::load(&self.paths.settings()).inspect_err(|_| {
            let mut state = self.state();
            state.stamp = checkout::build_stamp(&state.settings.checkout);
        })
    }

    /// Take a started server as the one shown, unless the person asked for another page since
    /// `turn`: then it is stopped again, and its address is never trusted. Whether it was taken.
    fn admit(&self, turn: u64, server: Server) -> bool {
        let mut server = Some(server);
        self.turns.within(turn, || {
            // The origin trusted is the one this child announced and that passed the
            // loopback check; nothing a page does can change it.
            self.gate.serve(server.as_ref().map(Server::url));
            self.state().server = server.take();
        });
        // One still here was not taken; it is stopped as it is dropped.
        server.is_none()
    }

    /// Start the server for `settings` and show its page: the operator's address, exactly as
    /// announced, or the page at the view the window had; or say why it could not start.
    fn serve(
        &self,
        app: &AppHandle,
        window: &WebviewWindow,
        settings: &Settings,
        view: Option<&str>,
        turn: u64,
    ) {
        match Server::start(settings, &self.paths.server_log(), &self.paths.server_pid()) {
            Ok(server) => {
                // An operator's page is opened at exactly the address the server announced,
                // which carries the action token; any other page at its address and the view.
                let target: Url = if let Some(operator) = server.operator() {
                    operator.url().clone()
                } else {
                    let mut plain = server.url().clone();
                    plain.set_fragment(view);
                    plain
                };
                let read_only = server.operator().is_none();
                let serving = format!("serving {}", server.url());
                if !self.admit(turn, server) {
                    return self.note(LEFT_BEHIND);
                }
                self.note(&serving);
                let _ = window.navigate(target);
                if read_only {
                    self.say_read_only(app);
                }
                if let Some(out) = &self.tour {
                    tour::take(window.clone(), out.clone(), self.paths.server_log());
                }
            }
            Err(error) => {
                self.note(&format!("the server did not start: {error:?}"));
                let status = Status::from_start_error(&error, &settings.checkout);
                self.send_at(turn, &status.url(), sent_to(window));
            }
        }
    }

    /// Whether the window asks the person something: one of the onboarding steps, no server.
    fn asking(&self, state: &State) -> bool {
        state.server.is_none()
            && self
                .shown
                .lock()
                .unwrap_or_else(std::sync::PoisonError::into_inner)
                .as_ref()
                .is_some_and(crate::onboarding::is_page)
    }

    /// One look of the watcher: a build that finished, or a server that stopped by itself. A
    /// build is no reason to take away a page the person is typing in; the start that follows
    /// that page serves it.
    fn look(&self) -> Look {
        let mut state = self.state();
        let now = checkout::build_stamp(&state.settings.checkout);
        if now.is_some() && now != state.stamp {
            if !self.asking(&state) {
                return Look::Rebuilt;
            }
            state.stamp = now;
        }
        if state
            .server
            .as_mut()
            .is_some_and(|server| !server.running())
        {
            if let Some(server) = state.server.take() {
                return Look::Stopped(Box::new(server));
            }
        }
        Look::Nothing
    }

    /// Watch, for as long as the app runs, for a finished UI build (restart and reload) and for
    /// a server that stopped by itself (say so).
    pub fn watch(app: AppHandle) {
        thread::spawn(move || loop {
            thread::sleep(WATCH_EVERY);
            let shell = app.state::<Shell>();
            let turn = shell.turns.now();
            match shell.look() {
                Look::Nothing => {}
                Look::Rebuilt => {
                    shell.note("the UI was rebuilt; restarting the server");
                    shell.restart(&app);
                }
                Look::Stopped(server) => {
                    drop(server);
                    shell.gate.serve(None);
                    shell.note("the server stopped by itself");
                    if let Some(window) = app.get_webview_window("main") {
                        shell.send_at(turn, &Status::stopped().url(), sent_to(&window));
                    }
                }
            }
        });
    }
}

/// What sends `window` to an address.
fn sent_to(window: &WebviewWindow) -> impl FnOnce(Url) + '_ {
    |address| {
        let _ = window.navigate(address);
    }
}

/// What the log says of a start that yielded to a page the person asked for.
const LEFT_BEHIND: &str = "a start was left: another page was asked for meanwhile";

/// What a start shows first.
#[derive(Debug, PartialEq, Eq)]
pub enum Opening {
    /// The onboarding page, at this step.
    Onboarding(&'static str),
    /// The app's own page: the operator UI cannot be shown, and this says why.
    Page(Status),
    /// Start the server and show the operator UI. With no runs yet, it says so itself.
    Serve,
}

/// What a start with `settings` shows first, making the default run root `root` if it is
/// served and missing. Whether any run exists yet plays no part: an empty run folder is
/// served like any other, and the operator UI shows its own empty state.
pub fn opening(settings: &Settings, root: &Path, mut note: impl FnMut(&str)) -> Opening {
    if !settings.onboarded {
        return Opening::Onboarding(if settings.intro_seen {
            "engine"
        } else {
            "intro"
        });
    }
    if operator_mode(settings) == OperatorMode::Ask {
        return Opening::Onboarding("operator");
    }
    if !checkout::is_checkout(&settings.checkout) {
        return Opening::Page(Status::no_checkout(&settings.checkout));
    }
    if settings.run_folders.iter().any(|folder| folder == root) {
        match runs::ensure(root) {
            Ok(runs::Root::Created) => note(&format!("made {}", runs::shown(root))),
            Ok(runs::Root::Existing) => {}
            Err(reason) => {
                note(&format!("the run folder was refused: {reason}"));
                return Opening::Page(Status::root_refused(&reason));
            }
        }
    }
    Opening::Serve
}

/// The view worth keeping across a relaunch: the window's fragment, unless it carries an
/// action token, which is never written to a file.
pub fn rememberable(fragment: Option<String>) -> Option<String> {
    fragment.filter(|f| !f.contains("act="))
}

/// What the app says when the UI opens read-only, and how to change that.
pub const READ_ONLY_NOTICE: &str = "No operator name is set, so the app can read everything \
    but approve or reject nothing. To decide from the app, choose physgate → Operator Name… \
    and give the name decisions are recorded under.";

/// How the operator UI is opened, from the settings.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum OperatorMode {
    /// Not asked yet: ask for the name, once.
    Ask,
    /// Asked, and no name given: the UI reads everything and acts on nothing.
    ReadOnly,
    /// Decisions are recorded under this name.
    Decide(String),
}

pub fn operator_mode(settings: &Settings) -> OperatorMode {
    match (&settings.operator, settings.operator_asked) {
        // A name kept from before that the server would refuse: asked for again, or the UI would
        // open at no start.
        (Some(name), _) if server::valid_operator(name).is_err() => OperatorMode::Ask,
        (Some(name), _) => OperatorMode::Decide(name.clone()),
        (None, false) => OperatorMode::Ask,
        (None, true) => OperatorMode::ReadOnly,
    }
}

/// What a reload does.
#[derive(Debug, PartialEq, Eq)]
pub enum Reload {
    /// Show the app's own page again, through a fresh ticket.
    ShowAgain(Url),
    /// Reload the server's page in place (a read-only page holds no token to lose).
    Page,
    /// Start the server again and load the operator's new address from the app's own page.
    Restart,
    /// Nothing to reload.
    Nothing,
}

/// What reloading `current` means, given the app's own page last shown and whether the server's
/// page is an operator's.
pub fn reload_target(current: &Url, shown: Option<&Url>, operator: bool) -> Reload {
    if current.scheme() == "tauri" {
        return shown.map_or(Reload::Nothing, |page| Reload::ShowAgain(page.clone()));
    }
    if operator {
        Reload::Restart
    } else {
        Reload::Page
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::navigation::Decision;
    use crate::testdir::TestDir;

    #[test]
    fn a_reload_shows_the_apps_own_page_again_through_a_fresh_ticket() {
        let page = Url::parse("tauri://localhost/index.html#%7B%7D").unwrap();
        let mut current = page.clone();
        current.set_query(Some("t=used-up"));
        assert_eq!(
            reload_target(&current, Some(&page), false),
            Reload::ShowAgain(page.clone())
        );
        assert_eq!(reload_target(&current, None, false), Reload::Nothing);
        let served = Url::parse("http://127.0.0.1:52011/#/runs").unwrap();
        assert_eq!(reload_target(&served, Some(&page), false), Reload::Page);
        // Shown again, the page gets a ticket of its own, not the used-up one.
        let gate = crate::navigation::Gate::default();
        let first = gate.issue(&page);
        assert_eq!(gate.decide(&first), Decision::OwnPage);
        let again = gate.issue(&page);
        assert_ne!(again, first);
        assert_eq!(gate.decide(&again), Decision::OwnPage);
    }

    #[test]
    fn the_name_is_asked_once_then_decides_or_leaves_the_ui_read_only() {
        let mut settings = Settings::default();
        assert_eq!(operator_mode(&settings), OperatorMode::Ask);
        settings.operator_asked = true;
        assert_eq!(operator_mode(&settings), OperatorMode::ReadOnly);
        settings.operator = Some("Ada Lovelace".into());
        assert_eq!(
            operator_mode(&settings),
            OperatorMode::Decide("Ada Lovelace".into())
        );
        // Read-only says how to set a name.
        assert!(READ_ONLY_NOTICE.contains("physgate → Operator Name…"));
        // A read-only start asks the server for no operator; a named one does.
        settings.operator = None;
        assert!(!crate::server::arguments(&settings)
            .iter()
            .any(|a| a.starts_with("--operator")));
        settings.operator = Some("Ada Lovelace".into());
        assert!(
            crate::server::arguments(&settings).contains(&"--operator=Ada Lovelace".to_string())
        );
        // One argument, so a name that starts with `-` is still taken as the name.
        settings.operator = Some("-x".into());
        assert!(crate::server::arguments(&settings).contains(&"--operator=-x".to_string()));
    }

    #[test]
    fn an_operators_reload_is_a_real_load_that_leaves_no_token_in_the_address() {
        // The operator's page, after the page took its token and cleared the address.
        let served = Url::parse("http://127.0.0.1:52011/#/collaboration/approval-queue").unwrap();
        // Not a navigation to the operator's address, which would be a fragment change on the
        // same document: a restart, which loads the new address from the app's own page.
        assert_eq!(reload_target(&served, None, true), Reload::Restart);
        // The restart goes through the app's own page (another origin) to the new address, so
        // the load is a new document, which takes the token and clears it from the address.
        let own = Url::parse("tauri://localhost/index.html#starting").unwrap();
        let next = Url::parse("http://127.0.0.1:52012/#act=fresh").unwrap();
        assert_ne!(own.origin(), next.origin(), "a cross-document load");
        // A read-only page holds no token: it reloads in place.
        assert_eq!(reload_target(&served, None, false), Reload::Page);
    }

    #[test]
    fn a_view_holding_an_action_token_is_never_remembered() {
        assert_eq!(
            rememberable(Some("/collaboration/approval-queue?run=0%2Frun".into())),
            Some("/collaboration/approval-queue?run=0%2Frun".into())
        );
        assert_eq!(rememberable(Some(format!("act={}", "made-up-token"))), None);
        assert_eq!(
            rememberable(Some(format!("/x?act={}", "made-up-token"))),
            None
        );
        assert_eq!(rememberable(None), None);
    }

    /// A checkout whose entry point records its arguments, announces an address and runs on.
    fn stand_in_checkout(dir: &Path) -> PathBuf {
        use std::os::unix::fs::PermissionsExt;
        let checkout = dir.join("checkout");
        let bin = checkout.join(".venv/bin");
        fs::create_dir_all(&bin).unwrap();
        fs::create_dir_all(checkout.join("ui")).unwrap();
        fs::write(checkout.join("pyproject.toml"), "").unwrap();
        let program = bin.join("physgate");
        fs::write(
            &program,
            format!(
                "#!/bin/sh\nprintf '%s\\n' \"$@\" > '{}'\n\
                 printf '{{\"url\": \"http://127.0.0.1:5555/\"}}\\n'\nwhile :; do sleep 1; done\n",
                dir.join("args.txt").display()
            ),
        )
        .unwrap();
        fs::set_permissions(&program, fs::Permissions::from_mode(0o700)).unwrap();
        checkout
    }

    #[test]
    fn a_start_with_an_empty_run_root_serves_the_operator_ui() {
        let dir = TestDir::new("empty-start");
        let root = dir.path().join("physgate-runs");
        let mut settings = Settings {
            checkout: stand_in_checkout(dir.path()),
            onboarded: true,
            intro_seen: true,
            operator_asked: true,
            ..Settings::default()
        };
        assert!(runs::with_default(&mut settings, &root));
        let mut notes = Vec::new();

        // The first start: the root is made, holds nothing, and the server is started.
        assert_eq!(
            opening(&settings, &root, |l| notes.push(l.to_string())),
            Opening::Serve
        );
        assert!(root.is_dir());
        assert_eq!(fs::read_dir(&root).unwrap().count(), 0, "no run in it");
        assert_eq!(notes, [format!("made {}", runs::shown(&root))]);

        // Later starts over a root still empty (a hidden file is no run) serve it too.
        fs::write(root.join(".DS_Store"), "").unwrap();
        assert_eq!(opening(&settings, &root, |_| {}), Opening::Serve);
        // So does a run folder of the operator's own choosing that holds nothing.
        let chosen = dir.path().join("chosen");
        fs::create_dir(&chosen).unwrap();
        let elsewhere = Settings {
            run_folders: vec![chosen.clone()],
            ..settings.clone()
        };
        assert_eq!(opening(&elsewhere, &root, |_| {}), Opening::Serve);

        // And the server it starts is given the empty root.
        let server = Server::start(
            &settings,
            &dir.path().join("server.log"),
            &dir.path().join("server.pid"),
        )
        .unwrap();
        assert_eq!(server.url().as_str(), "http://127.0.0.1:5555/");
        let args = fs::read_to_string(dir.path().join("args.txt")).unwrap();
        let args: Vec<&str> = args.lines().collect();
        let at = args.iter().position(|a| *a == "--root").unwrap();
        assert_eq!(args[at + 1], root.display().to_string());
        drop(server);
    }

    #[test]
    fn the_app_shows_its_own_page_only_when_the_ui_cannot_be_shown() {
        let dir = TestDir::new("own-page");
        let root = dir.path().join("physgate-runs");
        let ready = Settings {
            checkout: stand_in_checkout(dir.path()),
            run_folders: vec![root.clone()],
            onboarded: true,
            intro_seen: true,
            operator_asked: true,
            ..Settings::default()
        };
        // Onboarding and the name come first, as before.
        let fresh = Settings {
            onboarded: false,
            intro_seen: false,
            ..ready.clone()
        };
        assert_eq!(opening(&fresh, &root, |_| {}), Opening::Onboarding("intro"));
        let unnamed = Settings {
            operator_asked: false,
            ..ready.clone()
        };
        assert_eq!(
            opening(&unnamed, &root, |_| {}),
            Opening::Onboarding("operator")
        );
        // No checkout: the app's page, which says where to choose one.
        let lost = Settings {
            checkout: dir.path().join("nowhere"),
            ..ready.clone()
        };
        let Opening::Page(page) = opening(&lost, &root, |_| {}) else {
            panic!("no checkout is the app's own page");
        };
        assert_eq!(page.title, "No physgate checkout here");
        assert!(page
            .lines
            .iter()
            .any(|l| l.contains("Choose Another Checkout")));
        // A root that is not a folder: the app's page.
        fs::write(&root, "a file").unwrap();
        let Opening::Page(page) = opening(&ready, &root, |_| {}) else {
            panic!("a refused root is the app's own page");
        };
        assert_eq!(page.title, "The run folder can't be used");
    }

    /// A shell with its files in `dir`, and settings on disk naming `checkout`.
    fn shell_at(dir: &TestDir, checkout: &Path) -> Shell {
        let paths = Paths::at(dir.path().join("app"));
        let settings = Settings {
            checkout: checkout.to_path_buf(),
            ..Settings::default()
        };
        settings.save(&paths.settings()).unwrap();
        Shell::new(paths, None)
    }

    /// Finish a UI build in `checkout`, from sources of this digest.
    fn build(checkout: &Path, digest: &str) {
        let dist = checkout.join("ui/dist");
        fs::create_dir_all(&dist).unwrap();
        fs::write(
            dist.join(".physgate-build.json"),
            format!("{{\"sources_sha256\": \"{digest}\"}}"),
        )
        .unwrap();
    }

    #[test]
    fn a_change_made_in_the_app_keeps_what_was_written_in_the_file_by_hand() {
        let dir = TestDir::new("settings-by-hand");
        let shell = shell_at(&dir, dir.path());
        let path = shell.paths.settings();
        // While the app is open, a held-out path is written into the file.
        let mut by_hand = Settings::load(&path).unwrap();
        by_hand.held_out = vec![PathBuf::from("/made-up/one")];
        by_hand.save(&path).unwrap();
        shell.change_settings(|s| s.intro_seen = true).unwrap();
        let saved = Settings::load(&path).unwrap();
        assert_eq!(saved.held_out, [PathBuf::from("/made-up/one")]);
        assert!(saved.intro_seen, "and the change is made");
        assert_eq!(shell.settings(), saved);
        // A file that does not read is left byte for byte, whatever is chosen in the app.
        let broken = "{ \"held_out\": [\"/made-up/one\",] }";
        fs::write(&path, broken).unwrap();
        let why = shell.change_settings(|s| s.onboarded = true).unwrap_err();
        assert!(why.contains("not valid settings"), "{why}");
        assert!(why.contains("Open Settings File"), "{why}");
        assert_eq!(fs::read_to_string(&path).unwrap(), broken);
        // The same from an app opened over it, which starts out on the defaults.
        let opened = Shell::new(shell.paths.clone(), None);
        assert!(opened.change_settings(|s| s.onboarded = true).is_err());
        assert_eq!(fs::read_to_string(&path).unwrap(), broken);
        // With no file at all, what the app remembers is written.
        fs::remove_file(&path).unwrap();
        shell.change_settings(|s| s.onboarded = true).unwrap();
        let written = Settings::load(&path).unwrap();
        assert!(written.onboarded && written.intro_seen);
    }

    #[test]
    fn a_settings_file_that_does_not_read_starts_the_app_once_not_at_every_look() {
        let dir = TestDir::new("settings-loop");
        let checkout = dir.path().join("checkout");
        build(&checkout, "aa");
        let shell = shell_at(&dir, &checkout);
        fs::write(shell.paths.settings(), "{ not json").unwrap();
        assert!(shell.settings_for_a_start().is_err());
        assert!(matches!(shell.look(), Look::Nothing), "no build finished");
        // A build that does finish is still seen.
        build(&checkout, "bb");
        assert!(matches!(shell.look(), Look::Rebuilt));
    }

    #[test]
    fn another_checkout_s_build_is_no_new_build() {
        let dir = TestDir::new("other-checkout");
        let (one, two) = (dir.path().join("one"), dir.path().join("two"));
        build(&one, "aa");
        build(&two, "bb");
        let shell = shell_at(&dir, &one);
        shell.state().stamp = checkout::build_stamp(&one);
        assert!(matches!(shell.look(), Look::Nothing));
        shell
            .change_settings(|s| s.checkout.clone_from(&two))
            .unwrap();
        assert!(matches!(shell.look(), Look::Nothing), "nothing was built");
        build(&two, "cc");
        assert!(matches!(shell.look(), Look::Rebuilt));
        // A change of something else hides no build that finished meanwhile.
        shell.change_settings(|s| s.intro_seen = true).unwrap();
        assert!(matches!(shell.look(), Look::Rebuilt));
    }

    #[test]
    fn a_build_that_finishes_takes_no_page_away_from_a_person_who_is_asked_something() {
        let dir = TestDir::new("asked");
        let checkout = dir.path().join("checkout");
        build(&checkout, "aa");
        let shell = shell_at(&dir, &checkout);
        let shown = |page: Url| *shell.shown.lock().unwrap() = Some(page);
        shown(crate::onboarding::page("operator"));
        assert!(matches!(shell.look(), Look::Nothing));
        // On the app's status page, which waits for a build, it is what is waited for.
        build(&checkout, "bb");
        shown(Status::starting(&checkout).url());
        assert!(matches!(shell.look(), Look::Rebuilt));
    }

    #[test]
    fn a_start_yields_to_a_page_the_person_asked_for_since() {
        let dir = TestDir::new("turns");
        let checkout = stand_in_checkout(dir.path());
        let shell = shell_at(&dir, &checkout);
        let settings = shell.settings();
        let start = || {
            Server::start(
                &settings,
                &dir.path().join("server.log"),
                &dir.path().join("server.pid"),
            )
            .unwrap()
        };
        let page = Url::parse("http://127.0.0.1:5555/#/runs").unwrap();
        // The engine step is asked for while the server starts.
        let turn = shell.turns.now();
        let server = start();
        shell.turns.take();
        assert!(!shell.admit(turn, server), "the start is behind");
        assert_eq!(shell.gate().decide(&page), Decision::Refused);
        assert!(shell.state().server.is_none());
        assert!(!dir.path().join("server.pid").exists(), "it was stopped");
        assert_eq!(shell.turns.within(turn, || ()), None, "it shows no page");
        // A start nothing overtook is shown.
        let turn = shell.turns.now();
        assert!(shell.admit(turn, start()));
        assert_eq!(shell.gate().decide(&page), Decision::Served);
        assert_eq!(shell.turns.within(turn, || ()), Some(()));
        // A server that ends by itself is told from one that never started.
        let pid = fs::read_to_string(dir.path().join("server.pid")).unwrap();
        let pid: i32 = pid.lines().next().unwrap().parse().unwrap();
        // SAFETY: the stand-in server this test started and still holds.
        unsafe { libc::kill(pid, libc::SIGKILL) };
        let deadline = std::time::Instant::now() + Duration::from_secs(10);
        loop {
            match shell.look() {
                Look::Stopped(_) => break,
                _ => assert!(std::time::Instant::now() < deadline, "never seen to stop"),
            }
            thread::sleep(Duration::from_millis(20));
        }
        let code = include_str!("shell.rs");
        let told = code.split("Look::Stopped(server) => {").nth(1).unwrap();
        assert!(told
            .split("Status::")
            .nth(1)
            .unwrap()
            .starts_with("stopped()"));
    }

    #[test]
    fn a_start_left_behind_stops_no_server_and_sends_the_window_nowhere() {
        let dir = TestDir::new("left-behind");
        let shell = shell_at(&dir, dir.path());
        let served = Url::parse("http://127.0.0.1:5555/#/runs").unwrap();
        let asked = crate::onboarding::page("engine");
        let starting = Status::starting(dir.path()).url();
        let shown = || shell.shown.lock().unwrap().clone();
        let mut sent = Vec::new();
        shell.send(&asked, |to| sent.push(to));
        // The engine step was asked for after the start began.
        let turn = shell.turns.now();
        shell.turns.take();
        shell.gate().serve(Some(&served));
        assert!(!shell.make_way(turn));
        assert_eq!(shell.gate().decide(&served), Decision::Served);
        assert!(!shell.send_at(turn, &starting, |to| sent.push(to)));
        assert_eq!(sent.len(), 1, "the window stays where it is");
        assert_eq!(shown(), Some(asked), "and a reload shows that page again");
        // A start nothing overtook stops the server and shows its page, let in once.
        let turn = shell.turns.now();
        assert!(shell.make_way(turn));
        assert_eq!(shell.gate().decide(&served), Decision::Refused);
        assert!(shell.send_at(turn, &starting, |to| sent.push(to)));
        assert_eq!(shown(), Some(starting));
        assert_eq!(shell.gate().decide(&sent[1]), Decision::OwnPage);
        // A start and the watcher need the running app: held here is that they show a page and
        // stop a server in no other way than the two above.
        let code = include_str!("shell.rs")
            .split("#[cfg(test)]")
            .next()
            .unwrap();
        for (from, to, pages, served) in [
            ("pub fn restart(", "fn settings_for_a_start(", 4, 0),
            ("fn serve(", "fn asking(", 1, 1),
            ("pub fn watch(", "fn sent_to(", 1, 0),
        ] {
            let body = code.split(from).nth(1).unwrap().split(to).next().unwrap();
            assert_eq!(body.matches(".send_at(turn, ").count(), pages, "{from}");
            assert_eq!(body.matches(".navigate(").count(), served, "{from}");
            for past in [".go(", ".send(", ".stop_server("] {
                assert!(!body.contains(past), "{from} {past}");
            }
        }
        // The server's own page is shown only once its server was taken as the one shown.
        let serve = code.split("fn serve(").nth(1).unwrap();
        let taken = serve.find("if !self.admit(turn, server) {").unwrap();
        assert!(taken < serve.find(".navigate(").unwrap());
        let restart = code.split("pub fn restart(").nth(1).unwrap();
        let way = restart.find("if !self.make_way(turn) {").unwrap();
        assert!(way < restart.find("self.settings_for_a_start()").unwrap());
    }

    #[test]
    fn a_kept_name_the_server_would_refuse_is_asked_for_again() {
        let mut settings = Settings {
            operator: Some("Ada\u{200C}Lovelace".into()),
            operator_asked: true,
            ..Settings::default()
        };
        assert_eq!(operator_mode(&settings), OperatorMode::Ask);
        settings.operator = Some("Ada Lovelace".into());
        assert_ne!(operator_mode(&settings), OperatorMode::Ask);
    }

    #[test]
    fn stopping_the_server_stops_trusting_its_origin() {
        let dir = TestDir::new("stop-trust");
        let shell = Shell::new(Paths::at(dir.path().to_path_buf()), None);
        let page = Url::parse("http://127.0.0.1:52011/#/runs").unwrap();
        shell.gate().serve(Some(&page));
        assert_eq!(shell.gate().decide(&page), Decision::Served);
        shell.stop_server();
        assert_eq!(shell.gate().decide(&page), Decision::Refused);
    }
}
