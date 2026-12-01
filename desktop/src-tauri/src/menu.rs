//! The menu bar: every control the shell has. The served page gets none.

use std::path::{Path, PathBuf};
use std::process::Command;
use std::thread;
use std::time::Duration;

use tauri::menu::{
    CheckMenuItemBuilder, Menu, MenuBuilder, MenuEvent, MenuItemBuilder, Submenu, SubmenuBuilder,
};
use tauri::{AppHandle, Manager, Wry};
use tauri_plugin_dialog::{DialogExt, MessageDialogButtons, MessageDialogKind};

use crate::commands::plain;
use crate::config::Settings;
use crate::run_arguments::Verb;
use crate::shell::Shell;
use crate::steering::{self, Candidate, Plan, Records, Seen, Started, Steering};
use crate::update;

const CHECK_UPDATE: &str = "check-update";
const SETTINGS: &str = "settings";
const ENGINE: &str = "engine";
const REPLAY_INTRO: &str = "replay-intro";
const OPERATOR: &str = "operator";
const RELOAD: &str = "reload";
const RESTART: &str = "restart";
const SERVER_LOG: &str = "server-log";
const CHOOSE_CHECKOUT: &str = "checkout-choose";
const ADD_RUN_FOLDER: &str = "run-add";
const CHECKOUT_PREFIX: &str = "checkout:";
const REMOVE_PREFIX: &str = "run-remove:";
const RESUME_PREFIX: &str = "run-resume:";
const STOP_PREFIX: &str = "run-stop:";
const LIST_RUNS: &str = "run-list";

/// How often a run the app started is looked at, to see whether it has ended.
const RUN_WATCH_EVERY: Duration = Duration::from_millis(500);

/// One entry of the Run menu.
#[derive(Debug, Clone, PartialEq, Eq)]
struct RunItem {
    /// What a choice of it is known by; `None` for a line that only says something.
    id: Option<String>,
    label: String,
}

/// The Run menu's entries: a stop for each run the app started and still holds, then a resume
/// for each run offered that is not one of those. Each is known by the name `name` gives its
/// run's folder, never by its place in a list that is sorted again as runs write.
fn run_items(
    offered: &[Candidate],
    started: &[Started],
    name: impl Fn(&Path) -> usize,
) -> Vec<RunItem> {
    let mut items: Vec<RunItem> = started
        .iter()
        .map(|run| RunItem {
            id: Some(format!("{STOP_PREFIX}{}", name(&run.run_dir))),
            label: format!("Stop {}", run.run_id),
        })
        .collect();
    items.extend(
        offered
            .iter()
            .filter(|run| !started.iter().any(|held| held.run_dir == run.run_dir))
            .map(|run| RunItem {
                id: Some(format!("{RESUME_PREFIX}{}", name(&run.run_dir))),
                label: format!("Resume {}…", run.run_id),
            }),
    );
    if items.is_empty() {
        items.push(RunItem {
            id: None,
            label: "No run here that the app can resume".into(),
        });
    }
    items
}

/// The Run menu, from the runs in the served folders and the runs this launch started. What
/// it lists is remembered, so a later choice can only be one of these.
fn run_menu(app: &AppHandle, settings: &Settings) -> tauri::Result<Submenu<Wry>> {
    let steering = app.state::<Steering>();
    let offered = steering::candidates(&settings.run_folders);
    let started = steering.started();
    let mut run = SubmenuBuilder::new(app, "Run");
    for item in run_items(&offered, &started, |run_dir| steering.name_of(run_dir)) {
        run = match item.id {
            Some(id) => run.item(&MenuItemBuilder::with_id(id, plain(&item.label)).build(app)?),
            None => run.item(
                &MenuItemBuilder::new(plain(&item.label))
                    .enabled(false)
                    .build(app)?,
            ),
        };
    }
    steering.offer(offered, started);
    run.separator()
        .item(&MenuItemBuilder::with_id(LIST_RUNS, "Look for Runs Again").build(app)?)
        .build()
}

/// Build the menu bar from the current settings and worktrees.
pub fn build(app: &AppHandle) -> tauri::Result<Menu<Wry>> {
    let shell = app.state::<Shell>();
    let settings = shell.settings();
    let worktrees = shell.worktrees();

    let app_menu = SubmenuBuilder::new(app, "physgate")
        .about(None)
        .separator()
        .item(&MenuItemBuilder::with_id(CHECK_UPDATE, "Check for Shell Update…").build(app)?)
        .item(&MenuItemBuilder::with_id(ENGINE, "Engine…").build(app)?)
        .item(&MenuItemBuilder::with_id(REPLAY_INTRO, "Replay Intro").build(app)?)
        .item(&MenuItemBuilder::with_id(OPERATOR, "Operator Name…").build(app)?)
        .item(&MenuItemBuilder::with_id(SETTINGS, "Open Settings File").build(app)?)
        .separator()
        .hide()
        .hide_others()
        .show_all()
        .separator()
        .quit()
        .build()?;

    let edit = SubmenuBuilder::new(app, "Edit")
        .undo()
        .redo()
        .separator()
        .cut()
        .copy()
        .paste()
        .select_all()
        .build()?;

    let view = SubmenuBuilder::new(app, "View")
        .item(
            &MenuItemBuilder::with_id(RELOAD, "Reload")
                .accelerator("CmdOrCtrl+R")
                .build(app)?,
        )
        .item(
            &MenuItemBuilder::with_id(RESTART, "Restart Server")
                .accelerator("CmdOrCtrl+Shift+R")
                .build(app)?,
        )
        .separator()
        .item(&MenuItemBuilder::with_id(SERVER_LOG, "Show Server Log").build(app)?)
        .separator()
        .fullscreen()
        .build()?;

    let mut checkout = SubmenuBuilder::new(app, "Checkout");
    for (i, worktree) in worktrees.iter().enumerate() {
        checkout = checkout.item(
            &CheckMenuItemBuilder::with_id(format!("{CHECKOUT_PREFIX}{i}"), &worktree.label)
                .checked(worktree.path == settings.checkout)
                .build(app)?,
        );
    }
    let checkout = checkout
        .separator()
        .item(&MenuItemBuilder::with_id(CHOOSE_CHECKOUT, "Choose Another Checkout…").build(app)?)
        .build()?;

    let run = run_menu(app, &settings)?;

    let mut runs = SubmenuBuilder::new(app, "Run Folders");
    if settings.run_folders.is_empty() {
        runs = runs.item(
            &MenuItemBuilder::new("No run folders yet")
                .enabled(false)
                .build(app)?,
        );
    }
    for folder in &settings.run_folders {
        runs = runs.item(
            &MenuItemBuilder::new(folder.display().to_string())
                .enabled(false)
                .build(app)?,
        );
    }
    runs = runs.separator().item(
        &MenuItemBuilder::with_id(ADD_RUN_FOLDER, "Add Run Folder…")
            .accelerator("CmdOrCtrl+O")
            .build(app)?,
    );
    if !settings.run_folders.is_empty() {
        let mut remove = SubmenuBuilder::new(app, "Remove Run Folder");
        for (i, folder) in settings.run_folders.iter().enumerate() {
            remove = remove.item(
                &MenuItemBuilder::with_id(
                    format!("{REMOVE_PREFIX}{i}"),
                    folder.display().to_string(),
                )
                .build(app)?,
            );
        }
        runs = runs.item(&remove.build()?);
    }
    let runs = runs.build()?;

    let window = SubmenuBuilder::new(app, "Window")
        .minimize()
        .maximize()
        .separator()
        .close_window()
        .build()?;

    MenuBuilder::new(app)
        .items(&[&app_menu, &edit, &view, &checkout, &run, &runs, &window])
        .build()
}

/// Rebuild the menu bar after the settings changed.
pub fn refresh(app: &AppHandle) {
    let handle = app.clone();
    let _ = app.run_on_main_thread(move || {
        if let Ok(menu) = build(&handle) {
            let _ = handle.set_menu(menu);
        }
    });
}

/// Act on a menu choice. Anything that waits (a dialog, a server start) runs on its own thread.
pub fn on_event(app: &AppHandle, event: &MenuEvent) {
    let id = event.id().as_ref().to_string();
    let app = app.clone();
    match id.as_str() {
        CHECK_UPDATE => update::check(&app, true),
        ENGINE => app.state::<Shell>().onboard(&app, "engine"),
        REPLAY_INTRO => app.state::<Shell>().onboard(&app, "intro"),
        OPERATOR => app.state::<Shell>().onboard(&app, "operator"),
        SETTINGS => open_in_editor(app.state::<Shell>().settings_file()),
        SERVER_LOG => open_in_editor(app.state::<Shell>().paths.server_log()),
        RELOAD => {
            if let Some(window) = app.get_webview_window("main") {
                app.state::<Shell>().reload(&app, &window);
            }
        }
        RESTART => restart_in_background(app),
        LIST_RUNS => refresh(&app),
        ADD_RUN_FOLDER => {
            thread::spawn(move || {
                let picked = app
                    .dialog()
                    .file()
                    .set_title(crate::commands::plain(
                        "Add a run folder: a run, or a folder of runs",
                    ))
                    .blocking_pick_folder()
                    .and_then(|p| p.into_path().ok());
                if let Some(folder) = picked {
                    change(&app, |s| {
                        s.add_run_folder(folder);
                    });
                }
            });
        }
        CHOOSE_CHECKOUT => {
            thread::spawn(move || {
                let picked = app
                    .dialog()
                    .file()
                    .set_title(crate::commands::plain("Choose a physgate checkout"))
                    .blocking_pick_folder()
                    .and_then(|p| p.into_path().ok());
                if let Some(folder) = picked {
                    change(&app, |s| s.checkout = folder);
                }
            });
        }
        other => {
            if let Some(i) = index_after(other, CHECKOUT_PREFIX) {
                let chosen: Option<PathBuf> = app
                    .state::<Shell>()
                    .worktrees()
                    .get(i)
                    .map(|w| w.path.clone());
                if let Some(path) = chosen {
                    thread::spawn(move || change(&app, |s| s.checkout = path));
                }
            } else if let Some(i) = index_after(other, REMOVE_PREFIX) {
                thread::spawn(move || {
                    change(&app, |s| {
                        if i < s.run_folders.len() {
                            s.run_folders.remove(i);
                        }
                    });
                });
            } else if let Some(i) = index_after(other, RESUME_PREFIX) {
                thread::spawn(move || resume(&app, i));
            } else if let Some(i) = index_after(other, STOP_PREFIX) {
                thread::spawn(move || stop(&app, i));
            }
        }
    }
}

/// Say something in a native dialog with one button.
fn say(app: &AppHandle, title: &str, text: &str, kind: MessageDialogKind) {
    app.dialog()
        .message(plain(text))
        .title(plain(title))
        .kind(kind)
        .buttons(MessageDialogButtons::Ok)
        .blocking_show();
}

/// Ask in a native dialog; `true` only for the button that goes on.
fn ask(app: &AppHandle, title: &str, text: &str, go_on: &str) -> bool {
    app.dialog()
        .message(text)
        .title(plain(title))
        .kind(MessageDialogKind::Warning)
        .buttons(MessageDialogButtons::OkCancelCustom(
            plain(go_on),
            "Cancel".into(),
        ))
        .blocking_show()
}

/// The run's target repository: the one remembered for its folder if it still holds the run's
/// commit, else one picked now in a folder dialog, checked, and remembered. `None` if the
/// person picked none.
fn target_for(app: &AppHandle, records: &Records) -> Result<Option<PathBuf>, String> {
    let shell = app.state::<Shell>();
    let key = records.run_dir.display().to_string();
    if let Some(kept) = shell.settings().targets.get(&key) {
        if steering::require_target(kept, &records.target_head).is_ok() {
            return Ok(Some(kept.clone()));
        }
        shell.note("a remembered target repository no longer holds its run's commit; asking again");
    }
    let title = format!(
        "Choose the target repository of run {}: the one it was made on",
        records.run_id
    );
    let picked = app
        .dialog()
        .file()
        .set_title(plain(&title))
        .blocking_pick_folder()
        .and_then(|p| p.into_path().ok());
    let Some(picked) = picked else {
        return Ok(None);
    };
    let target = std::fs::canonicalize(&picked)
        .map_err(|e| format!("{} could not be read: {e}", crate::runs::shown(&picked)))?;
    steering::require_target(&target, &records.target_head)?;
    let kept = target.clone();
    shell.change_settings(|s| {
        s.targets.insert(key, kept);
    })?;
    Ok(Some(target))
}

/// What the button that goes on says.
fn go_on_label(verb: Verb) -> &'static str {
    match verb {
        Verb::Resume => "Resume",
        Verb::Run => "Start",
    }
}

/// The start of the run the menu listed under `name`, from the choice to the spawn. `Ok(None)`
/// when the person turned back.
fn start_offered(app: &AppHandle, name: usize) -> Result<Option<Started>, String> {
    let shell = app.state::<Shell>();
    let steering = app.state::<Steering>();
    let settings = shell.settings();
    let no_longer = || {
        "That run is no longer among the runs the app serves. Choose Run → Look for Runs \
         Again and pick it from the list."
            .to_string()
    };
    let candidate = steering.offered(name).ok_or_else(no_longer)?;
    if !steering::candidates(&settings.run_folders).contains(&candidate) {
        return Err(no_longer());
    }
    // From here to the spawn, no other start of this run begins.
    let claim = steering.claim(&candidate.run_dir)?;
    let records = steering::records(&candidate.run_dir)?;
    steering::require_undriven(&records.run_dir)?;
    let worktrees: Vec<PathBuf> = crate::checkout::worktrees(&settings.checkout)
        .into_iter()
        .map(|worktree| worktree.path)
        .collect();
    let checkout = steering::checkout_for(&records.commit, &worktrees)?;
    steering::require_one_driver(&checkout, &records.commit, steering::ONE_DRIVER_SINCE)?;
    let Some(target) = target_for(app, &records)? else {
        return Ok(None);
    };
    let plan = Plan {
        records,
        checkout,
        target,
        since: steering::ONE_DRIVER_SINCE.into(),
    };
    let text = steering::confirmation(&plan)?;
    let label = go_on_label(plan.records.verb);
    if !ask(app, &format!("{label} a run"), &text, label) {
        return Ok(None);
    }
    let started = steering.start(
        &claim,
        &plan,
        &shell.paths.run_logs(),
        crate::keychain::read,
    )?;
    shell.note(&format!(
        "started run {} from the menu; what it writes is in {}",
        started.run_id,
        started.log.display()
    ));
    Ok(Some(started))
}

/// Start the run the menu listed under `name`, say why if it was not started, and watch it.
fn resume(app: &AppHandle, name: usize) {
    match start_offered(app, name) {
        Ok(Some(started)) => watch_run(app.clone(), started.run_dir),
        Ok(None) => {}
        Err(problem) => {
            app.state::<Shell>()
                .note(&format!("a run was not started: {}", one_line(&problem)));
            say(
                app,
                "The run was not started",
                &problem,
                MessageDialogKind::Error,
            );
        }
    }
    refresh(app);
}

/// Ask a run the app started, listed under `name`, to stop, once the person has said so.
fn stop(app: &AppHandle, name: usize) {
    let steering = app.state::<Steering>();
    let Some(started) = steering.stoppable(name) else {
        return;
    };
    if !ask(
        app,
        "Stop a run",
        &steering::stop_confirmation(&started),
        "Stop",
    ) {
        return;
    }
    let shell = app.state::<Shell>();
    if steering.stop(&started.run_dir) {
        shell.note(&format!("asked run {} to stop", started.run_id));
    } else {
        say(
            app,
            "The run was not stopped",
            "The app holds that run no longer: it has ended already.",
            MessageDialogKind::Info,
        );
    }
    refresh(app);
}

/// Watch a run the app started until it ends; then note it, show the harness's own refusal if
/// it wrote one, and list the runs again.
fn watch_run(app: AppHandle, run_dir: PathBuf) {
    thread::spawn(move || loop {
        thread::sleep(RUN_WATCH_EVERY);
        match app.state::<Steering>().seen(&run_dir) {
            Seen::Going => {}
            Seen::NotHeld => break,
            Seen::Ended(ended) => {
                app.state::<Shell>().note(&format!(
                    "run {} ended: {}",
                    ended.about.run_id, ended.status
                ));
                refresh(&app);
                if let Some(said) = steering::outcome(&ended) {
                    say(&app, "A run stopped", &said, MessageDialogKind::Warning);
                }
                break;
            }
        }
    });
}

/// A message as one line of the shell's log.
fn one_line(text: &str) -> String {
    text.split_whitespace().collect::<Vec<_>>().join(" ")
}

fn index_after(id: &str, prefix: &str) -> Option<usize> {
    id.strip_prefix(prefix)?.parse().ok()
}

/// Change the settings, then restart so the server serves what they now name.
fn change(app: &AppHandle, edit: impl FnOnce(&mut crate::config::Settings)) {
    let shell = app.state::<Shell>();
    if let Err(problem) = shell.change_settings(edit) {
        app.dialog()
            .message(crate::commands::plain(&problem))
            .kind(MessageDialogKind::Error)
            .buttons(MessageDialogButtons::Ok)
            .blocking_show();
        return;
    }
    shell.restart(app);
}

pub fn restart_in_background(app: AppHandle) {
    thread::spawn(move || app.state::<Shell>().restart(&app));
}

/// Open a text file in the default editor.
fn open_in_editor(path: PathBuf) {
    if !path.exists() {
        return;
    }
    let _ = Command::new("/usr/bin/open").arg("-t").arg(path).spawn();
}

#[cfg(test)]
mod tests {
    use super::*;

    fn candidate(name: &str) -> Candidate {
        Candidate {
            run_dir: PathBuf::from("/runs").join(name),
            run_id: name.into(),
        }
    }

    fn started(name: &str) -> Started {
        Started {
            run_dir: PathBuf::from("/runs").join(name),
            run_id: name.into(),
            commit: "0".repeat(40),
            account: "team-a".into(),
            log: PathBuf::from("/logs").join(name),
        }
    }

    #[test]
    fn the_run_menu_offers_a_resume_per_run_and_a_stop_per_run_the_app_started() {
        let offered = [candidate("one"), candidate("two"), candidate("three")];
        let steering = Steering::default();
        // Names given in another order than the list's: an id is the run's name, not a place.
        for run in ["three", "two", "one"] {
            steering.name_of(&candidate(run).run_dir);
        }
        let items = run_items(&offered, &[started("two")], |run_dir| {
            steering.name_of(run_dir)
        });
        let shown: Vec<(Option<&str>, &str)> = items
            .iter()
            .map(|item| (item.id.as_deref(), item.label.as_str()))
            .collect();
        assert_eq!(
            shown,
            [
                (Some("run-stop:1"), "Stop two"),
                (Some("run-resume:2"), "Resume one…"),
                (Some("run-resume:0"), "Resume three…"),
            ],
            "a run the app holds is stopped, not resumed, and each is known by its own name"
        );
        // Each id reads back as the name it holds, and as nothing else.
        assert_eq!(index_after("run-resume:2", RESUME_PREFIX), Some(2));
        assert_eq!(index_after("run-stop:0", STOP_PREFIX), Some(0));
        assert_eq!(index_after("run-stop:0", RESUME_PREFIX), None);
        assert_eq!(index_after("run-resume:2", REMOVE_PREFIX), None);
        assert_eq!(index_after("run-remove:1", RESUME_PREFIX), None);
        assert_eq!(index_after(LIST_RUNS, RESUME_PREFIX), None);
        // No label is a command, and with nothing to offer the menu says so in a line that
        // cannot be chosen.
        for item in &items {
            assert!(!crate::commands::names_a_command(&item.label));
        }
        let empty = run_items(&[], &[], |_| 0);
        assert_eq!(empty.len(), 1);
        assert_eq!(empty[0].id, None);
    }

    #[test]
    fn a_choice_is_only_ever_one_of_the_runs_the_menu_listed() {
        let steering = Steering::default();
        let one = steering.name_of(&candidate("one").run_dir);
        let two = steering.name_of(&started("two").run_dir);
        assert!(steering.offered(one).is_none(), "nothing listed yet");
        steering.offer(vec![candidate("one")], vec![started("two")]);
        assert_eq!(steering.offered(one), Some(candidate("one")));
        assert_eq!(
            steering.offered(two),
            None,
            "two is listed to stop, not to resume"
        );
        assert_eq!(steering.stoppable(two), Some(started("two")));
        assert_eq!(steering.stoppable(one), None);
        // A run listed again after another sort is still the one its name names.
        steering.offer(vec![candidate("three"), candidate("one")], vec![]);
        assert_eq!(steering.offered(one), Some(candidate("one")));
        assert_eq!(steering.stoppable(two), None, "no longer listed: refused");
        // A run listed as started that the app does not hold is not signalled.
        assert!(!steering.stop(&started("two").run_dir));
    }

    #[test]
    fn the_button_that_goes_on_says_what_will_happen() {
        assert_eq!(go_on_label(Verb::Resume), "Resume");
        assert_eq!(go_on_label(Verb::Run), "Start");
        assert_eq!(one_line("a\n\n b\tc"), "a b c");
    }

    #[test]
    fn indexed_ids_are_read_back() {
        assert_eq!(index_after("checkout:3", CHECKOUT_PREFIX), Some(3));
        assert_eq!(index_after("run-remove:0", REMOVE_PREFIX), Some(0));
        assert_eq!(index_after("run-remove:x", REMOVE_PREFIX), None);
        assert_eq!(index_after("reload", CHECKOUT_PREFIX), None);
    }
}
