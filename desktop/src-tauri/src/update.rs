//! Updating the shell itself from the local channel: check, ask, install, relaunch.
//!
//! The operator UI never needs this: a UI change reaches the window by rebuilding the UI.
//! This is for changes to the shell (its menu, its pages, how it starts the server).

use std::time::Duration;

use tauri::{AppHandle, Manager};
use tauri_plugin_dialog::{DialogExt, MessageDialogButtons, MessageDialogKind};
use tauri_plugin_updater::UpdaterExt;

use crate::channel::Channel;
use crate::shell::Shell;

/// Check the channel. `asked` is true when the person chose the menu item, so every outcome
/// is reported; at launch only a found update is, and what came of installing it.
pub fn check(app: &AppHandle, asked: bool) {
    let app = app.clone();
    // Its own thread: the dialogs below wait for an answer, and must not hold up the
    // main thread or the async runtime while they do.
    std::thread::spawn(move || {
        let outcome = tauri::async_runtime::block_on(run(&app));
        let shell = app.state::<Shell>();
        match outcome {
            Ok(Some(note)) if asked => tell(&app, "Shell update", &note),
            Ok(_) => {}
            Err(problem) => {
                shell.note(&format!("update check failed: {}", problem.said));
                if should_tell(asked, &problem) {
                    tell(&app, "Shell update", &problem.said);
                }
            }
        }
    });
}

/// Why there is no new version now.
struct Problem {
    said: String,
    /// Whether the person had already chosen to install one.
    accepted: bool,
}

impl From<String> for Problem {
    fn from(said: String) -> Self {
        Self {
            said,
            accepted: false,
        }
    }
}

/// Whether the person is told of `problem`: always when they asked for the check, and always when
/// they had chosen to install what it found. A check of the app's own that fails says nothing.
fn should_tell(asked: bool, problem: &Problem) -> bool {
    asked || problem.accepted
}

/// What the person is told when the version they chose was not installed.
fn not_installed(version: &str, why: &str) -> Problem {
    Problem {
        said: format!(
            "Version {version} could not be installed, so this one goes on as it is: {why}"
        ),
        accepted: true,
    }
}

/// What happens to the view when the app reopens. An operator's page is opened at an address of
/// its own, which holds no view.
fn view_note(operator: bool) -> &'static str {
    if operator {
        "The operator UI opens at its first page."
    } else {
        "Your view is kept."
    }
}

/// The public key built into this copy of the app; empty when it was built without one.
fn public_key(app: &AppHandle) -> String {
    app.config()
        .plugins
        .0
        .get("updater")
        .and_then(|updater| updater.get("pubkey"))
        .and_then(serde_json::Value::as_str)
        .unwrap_or_default()
        .to_string()
}

/// `Ok(Some(note))` to tell the person, `Ok(None)` when an update was installed (the app
/// relaunches before this returns) or declined.
async fn run(app: &AppHandle) -> Result<Option<String>, Problem> {
    if public_key(app).is_empty() {
        return Err(Problem::from(
            "This copy of the app was built without an update key, so it cannot \
                    update itself."
                .to_string(),
        ));
    }
    let shell = app.state::<Shell>();
    let folder = shell.paths.updates();
    let Some(channel) = Channel::open(&folder).map_err(|e| format!("{}: {e}", folder.display()))?
    else {
        return Ok(Some("No shell update has been published yet.".into()));
    };
    let updater = app
        .updater_builder()
        .endpoints(vec![channel.manifest_url()])
        .map_err(|e| e.to_string())?
        .timeout(Duration::from_secs(60))
        // Both addresses are this app's own listener on loopback: never by way of a proxy the
        // system names, whose loopback is another machine's.
        .no_proxy()
        .build()
        .map_err(|e| e.to_string())?;
    let Some(update) = updater.check().await.map_err(|e| e.to_string())? else {
        let version = app.package_info().version.to_string();
        shell.note(&format!("update check: {version} is the newest"));
        return Ok(Some(format!(
            "This is the newest version of the shell ({version})."
        )));
    };
    shell.note(&format!(
        "update check: {} is published, {} is running",
        update.version, update.current_version
    ));
    // A scripted check of the update path, in a verification build only, answers the
    // question by environment instead of by click. The bundle is still verified against the
    // built-in key before anything is replaced.
    let scripted =
        crate::config::switch("PHYSGATE_DESKTOP_ACCEPT_UPDATE").is_some_and(|v| v == "1");
    if scripted {
        shell.note("update accepted by PHYSGATE_DESKTOP_ACCEPT_UPDATE=1");
    }
    let install = scripted
        || app
            .dialog()
            .message(crate::commands::plain(&format!(
                "Version {} of the physgate app is ready (this one is {}).\n\n\
             Installing takes a few seconds and reopens the app. {}",
                update.version,
                update.current_version,
                view_note(shell.settings().operator.is_some())
            )))
            .title("Update the physgate app?")
            .kind(MessageDialogKind::Info)
            .buttons(MessageDialogButtons::OkCancelCustom(
                "Install and Restart".into(),
                "Later".into(),
            ))
            .blocking_show();
    if !install {
        shell.note("update declined");
        return Ok(None);
    }
    update
        .download_and_install(|_, _| {}, || {})
        .await
        .map_err(|e| not_installed(&update.version, &e.to_string()))?;
    drop(channel);
    shell.note(&format!("update {} installed; relaunching", update.version));
    shell.remember_view(app);
    shell.stop_server();
    app.restart();
}

fn tell(app: &AppHandle, title: &str, message: &str) {
    app.dialog()
        .message(crate::commands::plain(message))
        .title(crate::commands::plain(title))
        .kind(MessageDialogKind::Info)
        .buttons(MessageDialogButtons::Ok)
        .blocking_show();
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn an_install_the_person_chose_never_fails_in_silence() {
        let found_nothing = Problem::from("made-up".to_string());
        assert!(!should_tell(false, &found_nothing), "a check at launch");
        assert!(should_tell(true, &found_nothing), "a check asked for");
        let chosen = not_installed("0.1.7", "made-up reason");
        assert!(should_tell(false, &chosen), "chosen at launch, and failed");
        assert!(should_tell(true, &chosen));
        assert!(chosen.said.contains("0.1.7") && chosen.said.contains("made-up reason"));
        // The one step after the person chose is the one that says so.
        let code = include_str!("update.rs");
        let install = code.split(".download_and_install(").nth(1).unwrap();
        let handled = install.split('?').next().unwrap();
        assert!(handled.contains("not_installed("), "{handled}");
    }

    #[test]
    fn the_update_check_goes_through_no_proxy() {
        // The builder needs the running app, so its call is read from the source.
        let code = include_str!("update.rs");
        let built = code
            .split(".updater_builder()")
            .nth(1)
            .and_then(|rest| rest.split(".build()").next())
            .unwrap();
        assert!(built.contains(".no_proxy()"), "{built}");
    }

    #[test]
    fn a_view_is_promised_only_where_it_is_kept() {
        assert!(view_note(false).contains("kept"));
        assert!(!view_note(true).contains("kept"));
        let readme: String = include_str!("../../README.md")
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ");
        assert!(!readme.contains("reloads by itself, and the view stays where it was"));
        assert!(readme.contains("With an operator name set, the page opens at its first view"));
    }
}
