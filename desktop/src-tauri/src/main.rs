//! physgate's desktop shell: one window showing the operator UI that `physgate ui` serves.
//!
//! The shell is never a second copy of the UI. It starts `physgate ui` from a checkout on
//! loopback, shows the page that server serves, and restarts it when the UI is rebuilt,
//! so a UI change never needs a new app. The app's own updater, fed from a folder on this
//! machine, only carries changes to the shell itself.
//!
//! The served page gets no access to the app: no capability is granted to any remote
//! address, the window may only go to the server's own origin or the shell's bundled
//! page, and it may open no other window. Every control is in the native menu bar.

mod channel;
mod checkout;
mod commands;
mod config;
mod download;
mod engine;
mod instance;
mod keychain;
mod menu;
mod navigation;
mod onboarding;
mod printable;
mod run_arguments;
mod runs;
mod server;
mod shell;
mod signals;
mod status;
mod steering;
mod terminal;
#[cfg(test)]
mod testdir;
mod tour;
mod update;
#[cfg(feature = "walkthrough")]
mod walkthrough;

use std::path::PathBuf;
use std::time::Duration;

use tauri::webview::{DownloadEvent, NewWindowResponse};
use tauri::{Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};

use crate::config::Paths;
use crate::shell::Shell;

/// The app's folders. A trial build starts only with a trial folder and run root of its own,
/// so it never reads the installed app's settings, `server.pid` or update channel, nor its run
/// folder; without them it says why and exits.
fn paths_or_exit() -> Paths {
    let checked = Paths::from_env().and_then(|paths| {
        if !config::PUBLISHED_BUILD {
            // The trial folder is made first, so the run root is judged against the folder
            // itself, by identity.
            std::fs::create_dir_all(paths.root())
                .map_err(|e| format!("{} could not be made: {e}", paths.root().display()))?;
            runs::check_trial_root(&runs::default_root(&paths), paths.root())?;
        }
        Ok(paths)
    });
    checked.unwrap_or_else(|problem| {
        eprintln!("physgate: {problem}");
        std::process::exit(2);
    })
}

/// Where a trial build's `~/Library` should be (its web storage and caches), if this
/// process is not there yet: inside its trial folder, so a trial run makes nothing in the
/// operator's `~/Library`. `None` for the published build, or once it is so.
fn confinement(
    published: bool,
    root: &std::path::Path,
    current: Option<&std::ffi::OsStr>,
) -> Option<PathBuf> {
    if published {
        return None;
    }
    let wanted = root.join("user-home");
    (current != Some(wanted.as_os_str())).then_some(wanted)
}

/// A trial build restarts itself, once and before anything else starts, with its home for
/// `~/Library` inside its trial folder. The Keychain is not moved by this.
fn confine_trial_build(paths: &Paths) {
    use std::os::unix::process::CommandExt;
    let current = std::env::var_os("CFFIXED_USER_HOME");
    let Some(wanted) = confinement(config::PUBLISHED_BUILD, paths.root(), current.as_deref())
    else {
        return;
    };
    let _ = std::fs::create_dir_all(&wanted);
    let problem = std::env::current_exe().map(|exe| {
        std::process::Command::new(exe)
            .args(std::env::args_os().skip(1))
            .env("CFFIXED_USER_HOME", &wanted)
            .exec()
    });
    eprintln!("physgate: a trial build could not restart inside its trial folder: {problem:?}");
    std::process::exit(2);
}

/// Claim the data folder for this instance, before anything starts: if another instance has
/// it, ask that one to come forward and quit here.
fn claim_or_exit(paths: &Paths) -> (Option<std::os::unix::net::UnixListener>, Option<PathBuf>) {
    let claimed = std::fs::create_dir_all(paths.root())
        .and_then(|()| instance::socket_path(paths.root()))
        .and_then(|socket| instance::claim(&socket).map(|claim| (claim, socket)));
    match claimed {
        Ok((instance::Claim::HandedOver, _)) => std::process::exit(0),
        Ok((instance::Claim::First(listener), socket)) => (Some(listener), Some(socket)),
        Err(problem) => {
            config::note(paths, &format!("no single-instance guard: {problem}"));
            (None, None)
        }
    }
}

/// Run in every page of the window before its own scripts: a mark by which the operator UI knows
/// that it is shown in the app, where an outside address leads nowhere, and shows such an
/// address as text to copy. It gives the page no way to call the app.
const IN_THE_APP: &str = "Object.defineProperty(window, '__physgateApp', { value: true });";

/// The one window, with its navigation gate: it goes only where the gate allows, opens no
/// other window, saves only a build file of the running server to the place the person chose,
/// and logs every refusal with any action token withheld.
fn build_window(app: &tauri::App, shell: &Shell) -> tauri::Result<()> {
    let gate = shell.gate();
    let download_gate = shell.gate();
    let refusals = shell.paths.clone();
    let new_windows = shell.paths.clone();
    let downloads = shell.paths.clone();
    let saves = download::Downloads::default();
    let telling = app.handle().clone();
    // The window's first load: the app's own page with no state in its address, which shows
    // only "Starting". One ticket, for exactly the address the webview reports.
    gate.first_load();
    let mut window = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
        .title("physgate")
        .inner_size(1360.0, 900.0)
        .min_inner_size(760.0, 560.0)
        // A data store that is never written to disk: no page, and no address the operator's
        // page was opened at (it carries the action token), reaches WebKit's caches, whatever
        // a server sends.
        .incognito(true)
        .initialization_script(IN_THE_APP)
        .on_navigation(move |url| {
            let decision = gate.decide(url);
            if decision == navigation::Decision::Refused {
                config::note(
                    &refusals,
                    &format!("navigation refused: {}", navigation::loggable(url)),
                );
            }
            decision != navigation::Decision::Refused
        })
        .on_new_window(move |url, _| {
            config::note(
                &new_windows,
                &format!("new window refused: {}", navigation::loggable(&url)),
            );
            NewWindowResponse::Deny
        })
        // A build file the served page saves: WebKit asks where, on the main thread, and the
        // person chooses in the save dialog; anything else is refused and nothing is written.
        // What arrived takes the chosen place only once it is the file that was asked for. A
        // save that is refused or fails is said in a dialog.
        .on_download(move |_, event| match event {
            DownloadEvent::Requested { url, destination } => {
                match download::requested(&download_gate, &url, destination, download::save_dialog)
                {
                    Ok(saving) => {
                        saves.begun(saving);
                        true
                    }
                    Err(not_begun) => {
                        let (shown, why) = (navigation::loggable(&url), not_begun.why());
                        config::note(&downloads, &format!("download refused: {shown}: {why}"));
                        if let Some(text) = not_begun.told() {
                            menu::tell_not_saved(&telling, text);
                        }
                        false
                    }
                }
            }
            DownloadEvent::Finished { url, success, .. } => {
                let shown = navigation::loggable(&url);
                match saves.finished(&url, success) {
                    Some(Ok(_)) => config::note(&downloads, &format!("download saved: {shown}")),
                    None => config::note(&downloads, &format!("download ended: {shown}")),
                    Some(Err(why)) => {
                        config::note(&downloads, &format!("download failed: {shown}: {why}"));
                        menu::tell_not_saved(&telling, download::not_saved(&why));
                    }
                }
                true
            }
            _ => false,
        });
    if shell.tour().is_some() {
        window = window.initialization_script(tour::WATCH_SCRIPT);
    }
    window.build()?;
    Ok(())
}

/// A second launch reached this one: bring the window forward.
fn hand_over(app: &tauri::AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
    app.state::<Shell>()
        .note("a second launch was handed to this one");
}

/// What the log says of the `PATH` runs started from the menu get: of entries left out of it,
/// how many, never which.
fn login_path_said(asked: &steering::LoginPath) -> String {
    match asked {
        steering::LoginPath::Found { dropped, .. } => {
            let said = "runs started from the menu get the login shell's PATH";
            match dropped {
                0 => said.into(),
                1 => format!("{said}; 1 empty or relative entry of it was left out"),
                n => format!("{said}; {n} empty or relative entries of it were left out"),
            }
        }
        steering::LoginPath::NotUsable => {
            "the login shell's PATH is not used: it holds a character that does not \
             show, is too long, or has no absolute entry; runs started from the menu get the app's own"
                .into()
        }
        steering::LoginPath::TimedOut => format!(
            "the login shell did not give its PATH within {} seconds; runs started from the \
             menu get the app's own",
            steering::LOGIN_PATH_LIMIT.as_secs()
        ),
        steering::LoginPath::NotGiven => {
            "the login shell gave no PATH; runs started from the menu get the app's own".into()
        }
    }
}

/// Catch the stopping signals; when one comes, stop the server and quit.
fn stop_on_signal(app: tauri::AppHandle) {
    signals::install();
    std::thread::spawn(move || loop {
        std::thread::sleep(Duration::from_millis(100));
        if signals::requested() {
            let shell = app.state::<Shell>();
            shell.note("asked to stop by a signal; stopping the server");
            shell.stop_server();
            app.exit(0);
            break;
        }
    });
}

fn main() {
    #[cfg(feature = "walkthrough")]
    if let Err(problem) = walkthrough::preflight(
        config::switch("PHYSGATE_DESKTOP_WALKTHROUGH").as_deref(),
        config::switch("PHYSGATE_DESKTOP_CLAUDE").as_deref(),
    ) {
        eprintln!("physgate: {problem}");
        std::process::exit(2);
    }
    let paths = paths_or_exit();
    confine_trial_build(&paths);
    let (listener, socket) = claim_or_exit(&paths);
    let tour = config::switch("PHYSGATE_DESKTOP_TOUR").map(PathBuf::from);
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(Shell::new(paths, tour))
        .manage(engine::SignIn::default())
        .manage(steering::Steering::default())
        .manage(menu::Places::default())
        .invoke_handler(tauri::generate_handler![
            onboarding::onboarding_state,
            onboarding::claude_code_detect,
            onboarding::claude_code_install,
            onboarding::sign_in_start,
            onboarding::sign_in_status,
            onboarding::sign_in_return,
            onboarding::sign_in_cancel,
            onboarding::sign_in_in_terminal,
            onboarding::store_secret,
            onboarding::forget_secret,
            onboarding::test_api_key,
            onboarding::choose_engine,
            onboarding::device_report,
            onboarding::intro_seen,
            onboarding::finish_onboarding,
            onboarding::operator_state,
            onboarding::set_operator,
        ])
        .setup(|app| {
            let handle = app.handle().clone();
            let shell = app.state::<Shell>();
            build_window(app, &shell)?;
            app.set_menu(menu::build(&handle)?)?;
            shell.note(&format!(
                "launched version {}",
                handle.package_info().version
            ));
            if let Some(pid) = server::reap(&shell.paths.server_pid()) {
                shell.note(&format!(
                    "stopped a server ({pid}) an earlier run left behind"
                ));
            }
            stop_on_signal(handle.clone());
            // The PATH runs started from the menu get, asked of the login shell once, now, so
            // no start waits for it.
            let asking = handle.clone();
            std::thread::spawn(move || {
                let said = login_path_said(asking.state::<steering::Steering>().login_path());
                asking.state::<Shell>().note(&said);
            });
            if let Some(listener) = listener {
                let forward = handle.clone();
                instance::listen(listener, move || hand_over(&forward));
            }
            menu::restart_in_background(handle.clone());
            Shell::watch(handle.clone());
            #[cfg(feature = "walkthrough")]
            walkthrough::start(handle.clone());
            #[cfg(feature = "walkthrough")]
            walkthrough::decide(handle.clone());
            let later = handle.clone();
            std::thread::spawn(move || {
                std::thread::sleep(Duration::from_secs(4));
                update::check(&later, false);
            });
            Ok(())
        })
        .on_menu_event(|app, event| menu::on_event(app, &event))
        .build(tauri::generate_context!())
        .expect("the app could not be built");
    app.run(move |app, event| {
        if let RunEvent::Exit = event {
            app.state::<Shell>().stop_server();
            if let Some(socket) = &socket {
                let _ = std::fs::remove_file(socket);
            }
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::ffi::OsStr;
    use std::path::Path;

    #[test]
    fn the_window_keeps_nothing_on_disk() {
        // The window is built with a non-persistent data store: read from the source, so the
        // call cannot drop out unnoticed.
        assert!(include_str!("main.rs").contains(".incognito(true)"));
    }

    #[test]
    fn a_login_path_that_is_not_used_is_not_said_to_be_missing() {
        let said = login_path_said(&steering::LoginPath::NotUsable);
        assert!(said.contains("no absolute entry"), "{said}");
        assert!(!said.contains("gave no PATH"), "{said}");
        assert!(login_path_said(&steering::LoginPath::NotGiven).contains("gave no PATH"));
    }

    #[test]
    fn the_log_says_how_many_entries_of_the_login_path_were_left_out_and_never_which() {
        let said = |dropped| {
            login_path_said(&steering::LoginPath::Found {
                path: "/kept/folder".into(),
                dropped,
            })
        };
        assert!(!said(0).contains("left out"), "{}", said(0));
        assert!(
            said(1).contains("1 empty or relative entry of it was left out"),
            "{}",
            said(1)
        );
        assert!(
            said(3).contains("3 empty or relative entries of it were left out"),
            "{}",
            said(3)
        );
        assert!(!said(3).contains("/kept"), "{}", said(3));
    }

    #[test]
    fn a_save_that_is_refused_or_fails_is_shown_in_a_dialog() {
        // Read from the source, so that neither dialog can become a line of the log alone.
        let source = include_str!("main.rs");
        let code = &source[..source.find("mod tests {").unwrap()];
        let from = |text: &str, mark: &str| text[text.find(mark).expect(mark)..].to_string();
        let refused = from(code, "Err(not_begun) => {");
        let refused = &refused[..refused.find("DownloadEvent::Finished").unwrap()];
        let shown: String = refused.split_whitespace().collect();
        assert!(
            shown.contains(
                "ifletSome(text)=not_begun.told(){menu::tell_not_saved(&telling,text);}false"
            ),
            "{refused}"
        );
        let failed = from(code, "Some(Err(why)) => {");
        let failed = &failed[..failed.find("_ => false").unwrap()];
        assert!(
            failed.contains("menu::tell_not_saved(&telling, download::not_saved(&why));"),
            "{failed}"
        );
    }

    #[test]
    fn a_page_is_told_it_is_in_the_app_and_nothing_else() {
        // The one script the window is always built with: a fixed mark that reads nothing and
        // calls nothing, and that a page cannot change.
        assert_eq!(
            IN_THE_APP,
            "Object.defineProperty(window, '__physgateApp', { value: true });"
        );
        let source = include_str!("main.rs");
        let code = &source[..source.find("mod tests {").unwrap()];
        assert!(code.contains(".initialization_script(IN_THE_APP)"));
        // The operator UI reads the mark under the same name.
        assert!(include_str!("../../../ui/src/shell/inApp.ts").contains("__physgateApp"));
    }

    #[test]
    fn a_trial_build_keeps_its_library_inside_its_trial_folder() {
        let root = Path::new("/trial/home");
        let wanted = root.join("user-home");
        assert_eq!(
            confinement(true, root, None),
            None,
            "the published build stays put"
        );
        assert_eq!(confinement(false, root, None), Some(wanted.clone()));
        assert_eq!(
            confinement(false, root, Some(OsStr::new("/elsewhere"))),
            Some(wanted.clone())
        );
        assert_eq!(
            confinement(false, root, Some(wanted.as_os_str())),
            None,
            "once is enough"
        );
    }
}
