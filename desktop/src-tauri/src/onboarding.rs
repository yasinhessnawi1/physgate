//! The commands the onboarding page calls: the welcome, the engine step, and the hand-over to
//! the operator UI.
//!
//! Only the app's own bundled pages can call these (the onboarding capability names no
//! remote address), and the window reaches those pages only where the shell sends it.
//! Credentials pass one way: in from the sign-in or the key field, into the Keychain. No
//! command returns one, and the state a page can read says only whether one is kept.

// Tauri hands a command its arguments by value (the app handle, the managed state), so a
// command cannot take them by reference.
#![allow(clippy::needless_pass_by_value)]

use std::path::PathBuf;

use tauri::{AppHandle, Manager, State, Url};

use crate::commands::{plain, plain_err};
use crate::config::Settings;
use crate::engine::{self, ClaudeCode, Device, SignIn, SignInView};
use crate::keychain::{self, Secret};
use crate::shell::Shell;

/// The onboarding page, opened at a step: `intro` or `engine`.
pub fn page(step: &str) -> Url {
    let mut url = Url::parse("tauri://localhost/onboarding.html").expect("the page address parses");
    url.set_fragment(Some(step));
    url
}

/// Whether `url` is the onboarding page, at any step.
pub fn is_page(url: &Url) -> bool {
    url.scheme() == "tauri" && url.path() == page("").path()
}

#[tauri::command]
pub fn onboarding_state(app: AppHandle) -> serde_json::Value {
    page_state(
        &app.state::<Shell>().settings(),
        keychain::is_stored(Secret::SubscriptionToken),
        keychain::is_stored(Secret::ApiKey),
    )
}

/// What the page reads: the settings' choices, the catalogue, and whether each credential is
/// kept. Never a credential, and never a command.
fn page_state(settings: &Settings, token_kept: bool, key_kept: bool) -> serde_json::Value {
    serde_json::json!({
        "intro_seen": settings.intro_seen,
        "engine": settings.engine,
        "implementer": settings.implementer_model,
        "reviewer": settings.reviewer_model,
        "catalogue": engine::catalogue(),
        "kept": {
            "subscription_token": token_kept,
            "api_key": key_kept,
        },
    })
}

/// Claude Code as the page shows it. What it printed of itself passes the command filter. It runs
/// three programs, so not on the window's own thread.
#[tauri::command(async)]
pub fn claude_code_detect() -> ClaudeCode {
    let mut found = engine::detect();
    for text in [
        &mut found.version,
        &mut found.auth_method,
        &mut found.subscription,
    ]
    .into_iter()
    .flatten()
    {
        *text = plain(text);
    }
    found
}

/// Open Terminal with Claude Code's official installer, on the operator's click.
#[tauri::command]
pub fn claude_code_install(app: AppHandle) -> Result<(), String> {
    let shell = app.state::<Shell>();
    shell.note("opened the Claude Code installer in Terminal");
    plain_err(engine::open_in_terminal(
        shell.paths.root(),
        "install-claude-code.command",
        &crate::terminal::install_script(),
    ))
}

fn claude_path() -> Result<PathBuf, String> {
    engine::detect()
        .path
        .map(PathBuf::from)
        .ok_or_else(|| "Claude Code is not installed".to_string())
}

#[tauri::command(async)]
pub fn sign_in_start(app: AppHandle, sign_in: State<'_, SignIn>) -> Result<SignInView, String> {
    app.state::<Shell>().note("sign-in for runs started");
    plain_err(sign_in.start(&claude_path()?))
}

#[tauri::command]
pub fn sign_in_status(sign_in: State<'_, SignIn>) -> SignInView {
    sign_in.view()
}

#[tauri::command]
pub fn sign_in_return(sign_in: State<'_, SignIn>) {
    sign_in.press_return();
}

#[tauri::command]
pub fn sign_in_cancel(sign_in: State<'_, SignIn>) {
    sign_in.cancel();
}

/// The fallback: sign in in Terminal, then paste the token into the masked field.
#[tauri::command(async)]
pub fn sign_in_in_terminal(app: AppHandle) -> Result<(), String> {
    let path = claude_path()?;
    let shell = app.state::<Shell>();
    shell.note("opened the sign-in in Terminal");
    plain_err(engine::open_in_terminal(
        shell.paths.root(),
        "sign-in-claude-code.command",
        &crate::terminal::sign_in_script(&path.display().to_string()),
    ))
}

/// Keep a credential typed or pasted into the page. It goes to the Keychain and nowhere else.
#[tauri::command]
pub fn store_secret(app: AppHandle, secret: Secret, value: String) -> Result<(), String> {
    let result = keychain::store(secret, value.trim());
    drop(value);
    let shell = app.state::<Shell>();
    match &result {
        Ok(()) => shell.note(&format!("{} kept in the Keychain", secret.account())),
        Err(_) => shell.note(&format!("{} refused", secret.account())),
    }
    plain_err(result)
}

#[tauri::command]
pub fn forget_secret(app: AppHandle, secret: Secret) -> Result<(), String> {
    let result = keychain::forget(secret);
    app.state::<Shell>()
        .note(&removal_noted(secret, result.is_ok()));
    plain_err(result)
}

/// What the log says of a removal: that it happened only when it did.
fn removal_noted(secret: Secret, removed: bool) -> String {
    let account = secret.account();
    if removed {
        format!("{account} removed from the Keychain")
    } else {
        format!("{account} not removed: the Keychain refused")
    }
}

/// The one request the app makes for the operator, only on this click: is the kept key
/// accepted by Anthropic?
#[tauri::command]
pub async fn test_api_key(app: AppHandle) -> Result<String, String> {
    app.state::<Shell>()
        .note("Test Key: one request to api.anthropic.com, asked for by the operator");
    plain_err(engine::test_api_key().await.map(|said| plain(&said)))
}

#[tauri::command]
pub fn choose_engine(
    app: AppHandle,
    engine: String,
    implementer: Option<String>,
    reviewer: Option<String>,
) -> Result<(), String> {
    plain_err(engine::check_choice(
        &engine,
        implementer.as_deref(),
        reviewer.as_deref(),
    ))?;
    let api = engine == "claude-api";
    plain_err(app.state::<Shell>().change_settings(|s| {
        s.engine = Some(engine);
        if api {
            s.implementer_model = implementer;
            s.reviewer_model = reviewer;
        }
    }))
}

#[tauri::command(async)]
pub fn device_report() -> Device {
    engine::device()
}

#[tauri::command]
pub fn intro_seen(app: AppHandle) -> Result<(), String> {
    plain_err(
        app.state::<Shell>()
            .change_settings(|s| s.intro_seen = true),
    )
}

/// The operator's name as the page asks for it: the one set, and the default to offer.
#[tauri::command]
pub fn operator_state(app: AppHandle) -> serde_json::Value {
    serde_json::json!({
        "current": app.state::<Shell>().settings().operator,
        "suggested": crate::server::account_full_name(),
    })
}

/// Record who decides in the app (`None` leaves it read-only), then start the UI again with
/// it. Asked once; physgate → Operator Name… changes it.
#[tauri::command]
pub fn set_operator(app: AppHandle, name: Option<String>) -> Result<(), String> {
    let name = plain_err(name.map(|n| crate::server::valid_operator(&n)).transpose())?;
    plain_err(app.state::<Shell>().change_settings(|s| {
        s.operator = name;
        s.operator_asked = true;
    }))?;
    crate::menu::restart_in_background(app);
    Ok(())
}

/// Done: remember it, and show the operator UI.
#[tauri::command]
pub fn finish_onboarding(app: AppHandle) -> Result<(), String> {
    plain_err(app.state::<Shell>().change_settings(|s| {
        s.onboarded = true;
        s.intro_seen = true;
    }))?;
    crate::menu::restart_in_background(app);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn no_capability_reaches_a_remote_address() {
        let text = include_str!("../capabilities/onboarding.json");
        let capability: serde_json::Value = serde_json::from_str(text).unwrap();
        assert!(
            capability.get("remote").is_none(),
            "a remote URL is granted"
        );
        assert_eq!(capability["windows"], serde_json::json!(["main"]));
        let config: serde_json::Value =
            serde_json::from_str(include_str!("../tauri.conf.json")).unwrap();
        assert_eq!(
            config["app"]["security"]["capabilities"],
            serde_json::json!(["onboarding"]),
            "only this capability is enabled"
        );
    }

    #[test]
    fn the_state_the_page_reads_names_no_command() {
        for (token, key) in [(false, false), (true, true)] {
            let state = page_state(&Settings::default(), token, key);
            let shown = serde_json::to_string(&state).unwrap();
            assert!(!crate::commands::names_a_command(&shown), "{shown}");
            for gone in ["handover", "install_command"] {
                assert!(state.get(gone).is_none(), "{gone} is back: {shown}");
            }
        }
    }

    #[test]
    fn the_state_a_page_reads_never_holds_a_credential() {
        // The page's state is built from booleans, the settings' names and the catalogue;
        // this checks the catalogue, its one fixed text.
        assert!(!engine::CATALOGUE.contains("sk-ant-"));
    }

    #[test]
    fn a_removal_is_logged_only_when_it_happened() {
        let removed = removal_noted(Secret::SubscriptionToken, true);
        assert_eq!(removed, "CLAUDE_CODE_OAUTH_TOKEN removed from the Keychain");
        let refused = removal_noted(Secret::SubscriptionToken, false);
        assert!(refused.contains("not removed"), "{refused}");
        // And the page shows why, after it has drawn the step again.
        let page = include_str!("../../status/onboarding.js");
        let forget = page
            .split("async function forget(secret) {")
            .nth(1)
            .and_then(|rest| rest.split("\n}\n").next())
            .expect("the page's removal");
        let drawn = forget.find("select(chosen)").unwrap();
        let said = forget.find("problem(refused)").unwrap();
        assert!(forget.contains("catch"), "{forget}");
        assert!(
            drawn < said,
            "drawing the step clears what was said: {forget}"
        );
    }

    #[test]
    fn what_runs_a_program_is_not_run_on_the_window_s_thread() {
        let source = include_str!("onboarding.rs");
        for command in [
            "claude_code_detect",
            "sign_in_start",
            "sign_in_in_terminal",
            "device_report",
        ] {
            let declared = source.find(&format!("pub fn {command}(")).unwrap();
            assert!(
                source[..declared]
                    .trim_end()
                    .ends_with("#[tauri::command(async)]"),
                "{command} holds up the window"
            );
        }
    }

    #[test]
    fn the_app_promises_no_question_nothing_asks_and_warns_before_what_cannot_be_undone() {
        let page = include_str!("../../status/onboarding.js");
        let readme: String = include_str!("../../README.md")
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ");
        for text in [page, &readme] {
            assert!(!text.contains("still ask the owner"));
            assert!(text.contains("spends as soon as it is started"));
        }
        // Runs hold on to the token they started on.
        let removing = page
            .split("const FORGET")
            .nth(1)
            .and_then(|rest| rest.split("api_key:").next())
            .unwrap();
        assert!(
            removing.contains("can only be resumed with it"),
            "{removing}"
        );
        // Reading the token in Terminal: once each time, never for every program from then on.
        assert!(readme.contains("never **Always Allow**"));
        assert!(!readme.contains("macOS asks you once to allow it"));
    }

    #[test]
    fn the_page_opens_at_its_step() {
        assert_eq!(
            page("intro").as_str(),
            "tauri://localhost/onboarding.html#intro"
        );
    }
}
