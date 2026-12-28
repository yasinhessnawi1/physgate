//! Credentials, kept in the macOS Keychain and nowhere else.
//!
//! The shell writes a credential straight from where it arrives (the sign-in's output, or
//! the key field) into the Keychain. It never writes one to a file, a log or the settings,
//! and no command hands one back to a page. Each item is a generic password under the
//! service `physgate`, with the account named after the variable a run reads it from.
//! No screen shows how to read one back: the app says only that a credential is kept.

use security_framework::base::Error;
use security_framework::item::{ItemClass, ItemSearchOptions, Limit};
use security_framework::passwords;
use serde::{Deserialize, Serialize};

/// The two credentials the harness can run on today.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Secret {
    /// The long-lived token `claude setup-token` prints, for runs with `auth: subscription`.
    SubscriptionToken,
    /// An Anthropic API key, for runs with `auth: api_key`.
    ApiKey,
}

impl Secret {
    /// The Keychain account, which is also the variable a run reads.
    pub fn account(self) -> &'static str {
        match self {
            Self::SubscriptionToken => "CLAUDE_CODE_OAUTH_TOKEN",
            Self::ApiKey => "ANTHROPIC_API_KEY",
        }
    }

    /// Whether `value` has the shape of this credential. It says nothing of whether it works.
    pub fn plausible(self, value: &str) -> bool {
        let prefix = match self {
            Self::SubscriptionToken => "sk-ant-oat",
            Self::ApiKey => "sk-ant-api",
        };
        value.starts_with(prefix)
            && value.len() >= 40
            && value
                .chars()
                .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_')
    }
}

/// The operator's own service. Only a published build names it.
const PUBLISHED_SERVICE: &str = "physgate";

/// The one service every trial build (verification, walkthrough) uses. Fixed when the app is
/// compiled, never read from the environment, so no trial run can reach the operator's items.
pub const TRIAL_SERVICE: &str = "physgate-trial";

use crate::config::PUBLISHED_BUILD;

/// The service a build of this kind uses: the operator's for a published build only.
const fn service_for(published: bool) -> &'static str {
    if published {
        PUBLISHED_SERVICE
    } else {
        TRIAL_SERVICE
    }
}

/// The Keychain service this build uses, fixed at compile time.
#[cfg(not(test))]
pub fn service() -> String {
    service_for(PUBLISHED_BUILD).into()
}

/// Under test, never the real service, by construction: a name of this test process's own.
/// No test, and nothing a test sets in the environment, can reach the operator's items.
#[cfg(test)]
pub fn service() -> String {
    format!("physgate-desktop-test-{}", std::process::id())
}

/// Keep `value` as `secret`, replacing any earlier one.
pub fn store(secret: Secret, value: &str) -> Result<(), String> {
    if !secret.plausible(value) {
        return Err(format!(
            "that does not look like a {}",
            match secret {
                Secret::SubscriptionToken => "Claude Code token",
                Secret::ApiKey => "Claude API key",
            }
        ));
    }
    passwords::set_generic_password(&service(), secret.account(), value.as_bytes())
        .map_err(|e| format!("the Keychain refused it: {e}"))
}

/// Whether a credential is kept, asked without reading it.
pub fn is_stored(secret: Secret) -> bool {
    ItemSearchOptions::new()
        .class(ItemClass::generic_password())
        .service(&service())
        .account(secret.account())
        .load_attributes(true)
        .limit(Limit::Max(1))
        .search()
        .is_ok_and(|found| !found.is_empty())
}

/// The one answer of the Keychain that says no such item is kept (`errSecItemNotFound`).
const NOT_FOUND: i32 = -25300;

/// Why a credential was not read. Only the Keychain's own "no such item" says none is kept.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Unread {
    /// None is kept.
    NotKept,
    /// The Keychain did not hand it over, with its own number: the question was turned down, it
    /// is locked, or something else. It says nothing of whether a credential is kept.
    Refused(i32),
    /// What is kept is not text.
    NotText,
}

impl Unread {
    /// What the engine step says of it.
    pub fn said(self) -> String {
        match self {
            Self::NotKept => "no credential is kept".into(),
            Self::Refused(code) => format!(
                "macOS did not let the app read the Keychain (its answer was {code}). That does \
                 not say the credential is gone: try again, and allow it when macOS asks"
            ),
            Self::NotText => "the kept credential is not text".into(),
        }
    }
}

/// What the Keychain's answer to a read means.
fn read_answer(answer: Result<Vec<u8>, i32>) -> Result<String, Unread> {
    match answer {
        Ok(bytes) => String::from_utf8(bytes).map_err(|_| Unread::NotText),
        Err(NOT_FOUND) => Err(Unread::NotKept),
        Err(code) => Err(Unread::Refused(code)),
    }
}

/// What the Keychain's answer to a removal means: removed, or nothing was there to remove; any
/// other answer removed nothing.
fn forget_answer(answer: Result<(), i32>) -> Result<(), String> {
    match answer {
        Ok(()) | Err(NOT_FOUND) => Ok(()),
        Err(code) => Err(format!(
            "macOS did not let the app change the Keychain (its answer was {code}), so the \
             credential was not removed. Try again, and allow it when macOS asks"
        )),
    }
}

/// The credential itself, for the one request the operator may ask for and for a run's start.
/// Never logged.
pub fn read(secret: Secret) -> Result<String, Unread> {
    read_answer(passwords::get_generic_password(&service(), secret.account()).map_err(Error::code))
}

/// Remove a credential; removing one that is not there is not an error, and one the Keychain did
/// not remove is.
pub fn forget(secret: Secret) -> Result<(), String> {
    forget_answer(
        passwords::delete_generic_password(&service(), secret.account()).map_err(Error::code),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn credentials_are_recognised_by_shape_only() {
        let token = format!("sk-ant-oat01-{}", "a".repeat(40));
        let key = format!("sk-ant-api03-{}", "b".repeat(40));
        assert!(Secret::SubscriptionToken.plausible(&token));
        assert!(
            !Secret::SubscriptionToken.plausible(&key),
            "a key is not a token"
        );
        assert!(Secret::ApiKey.plausible(&key));
        assert!(!Secret::ApiKey.plausible(&format!("sk-ant-api03-{}", "short")));
        assert!(!Secret::ApiKey.plausible(&format!("{key} trailing")));
        assert!(!Secret::ApiKey.plausible(&format!("{key}\n")));
    }

    #[test]
    fn only_a_published_build_names_the_operators_service() {
        assert_eq!(service_for(true), "physgate");
        assert_eq!(service_for(false), TRIAL_SERVICE);
        assert_ne!(TRIAL_SERVICE, PUBLISHED_SERVICE);
        // What the build being tested would use outside its tests.
        #[cfg(not(published))]
        assert_eq!(
            service_for(PUBLISHED_BUILD),
            TRIAL_SERVICE,
            "a trial build named physgate"
        );
        #[cfg(published)]
        assert_eq!(service_for(PUBLISHED_BUILD), PUBLISHED_SERVICE);
    }

    #[test]
    fn a_build_without_the_published_marker_cannot_name_the_operators_service() {
        // `cargo test` with no features: the build anyone gets from cargo build, cargo run or
        // tauri dev. It must be a trial build.
        #[cfg(not(published))]
        {
            assert!(!PUBLISHED_BUILD);
            assert_ne!(service_for(PUBLISHED_BUILD), "physgate");
        }
        #[cfg(published)]
        assert!(PUBLISHED_BUILD);
    }

    #[test]
    fn no_test_can_reach_the_operators_items() {
        assert_ne!(service(), "physgate");
        assert!(service().starts_with("physgate-desktop-test-"));
    }

    #[test]
    fn only_the_keychain_s_own_word_that_nothing_is_there_says_no_credential_is_kept() {
        assert_eq!(read_answer(Ok(b"made-up".to_vec())), Ok("made-up".into()));
        assert_eq!(read_answer(Err(-25300)), Err(Unread::NotKept));
        assert_eq!(read_answer(Ok(vec![0xFF])), Err(Unread::NotText));
        assert!(Unread::NotKept.said().contains("no credential is kept"));
        // The question turned down, a wrong password, a Keychain that may not ask.
        for code in [-128, -25293, -25308] {
            let why = read_answer(Err(code)).unwrap_err();
            assert_eq!(why, Unread::Refused(code));
            let said = why.said();
            assert!(!said.contains("no credential is kept"), "{said}");
            assert!(
                said.contains("does not say the credential is gone"),
                "{said}"
            );
            assert!(said.contains(&code.to_string()), "{said}");
        }
    }

    #[test]
    fn a_removal_the_keychain_refused_is_not_said_to_have_happened() {
        assert_eq!(forget_answer(Ok(())), Ok(()));
        assert_eq!(
            forget_answer(Err(-25300)),
            Ok(()),
            "nothing was there to remove"
        );
        for code in [-128, -25293, -25308] {
            let said = forget_answer(Err(code)).unwrap_err();
            assert!(said.contains("was not removed"), "{said}");
        }
    }

    #[test]
    #[ignore = "writes to this account's Keychain; scripts/check-desktop.sh runs it by name"]
    fn a_credential_goes_into_the_keychain_and_out_again() {
        let key = format!("sk-ant-api03-test-{}", "c".repeat(40));
        forget(Secret::ApiKey).unwrap();
        assert!(!is_stored(Secret::ApiKey));
        assert!(store(Secret::ApiKey, "not a key").is_err());
        assert!(!is_stored(Secret::ApiKey), "a refused value is not kept");
        store(Secret::ApiKey, &key).unwrap();
        assert!(is_stored(Secret::ApiKey));
        assert_eq!(read(Secret::ApiKey).unwrap(), key);
        forget(Secret::ApiKey).unwrap();
        assert_eq!(read(Secret::ApiKey), Err(Unread::NotKept));
        assert!(!is_stored(Secret::ApiKey));
    }
}
