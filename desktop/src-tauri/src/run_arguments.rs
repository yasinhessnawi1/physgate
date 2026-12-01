//! **Arguments only.** The words the shell hands the harness when it starts or resumes a run.
//!
//! Nothing in this file is ever shown to a person: its strings are the verb and the flags of
//! a command line the shell runs itself. So this file alone is left out of the rule that no
//! text of the shell names a terminal command, and a row of that rule holds its strings to
//! exactly the six below. Each value is an argument of its own, right after its flag, so
//! nothing a value holds can become a flag or a second argument; and only absolute paths are
//! taken, which no parser reads as a flag.

use std::ffi::OsString;
use std::path::Path;

/// What the harness is asked to do with the run.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Verb {
    /// Drive a decomposed run that no command has driven yet.
    Run,
    /// Take over a run a previous command left.
    Resume,
}

impl Verb {
    fn word(self) -> &'static str {
        match self {
            Self::Run => "run",
            Self::Resume => "resume",
        }
    }
}

/// The four folders a run is driven with.
#[derive(Debug, Clone, Copy)]
pub struct Places<'a> {
    pub run_dir: &'a Path,
    pub target: &'a Path,
    pub install: &'a Path,
    pub review_root: &'a Path,
}

/// The harness's arguments for `verb` on `places`; `None` if any place is not an absolute path.
pub fn arguments(verb: Verb, places: &Places<'_>) -> Option<Vec<OsString>> {
    let flagged = [
        ("--run-dir", places.run_dir),
        ("--target", places.target),
        ("--install", places.install),
        ("--review-root", places.review_root),
    ];
    if flagged.iter().any(|(_, place)| !place.is_absolute()) {
        return None;
    }
    let mut words = vec![OsString::from(verb.word())];
    for (flag, place) in flagged {
        words.push(flag.into());
        words.push(place.as_os_str().to_owned());
    }
    Some(words)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn places(run_dir: &Path) -> Places<'_> {
        Places {
            run_dir,
            target: Path::new("/t/repo"),
            install: Path::new("/i/hooks"),
            review_root: Path::new("/r/scratch"),
        }
    }

    #[test]
    fn each_value_follows_its_flag_as_one_argument() {
        let words = arguments(Verb::Resume, &places(Path::new("/runs/one"))).unwrap();
        assert_eq!(
            words,
            [
                "resume",
                "--run-dir",
                "/runs/one",
                "--target",
                "/t/repo",
                "--install",
                "/i/hooks",
                "--review-root",
                "/r/scratch"
            ]
        );
        assert_eq!(
            arguments(Verb::Run, &places(Path::new("/runs/one"))).unwrap()[0],
            "run"
        );
    }

    #[test]
    fn a_crafted_folder_name_stays_one_argument_and_adds_no_flag() {
        // A run folder named to look like more of the command line.
        let crafted = Path::new("/runs/x --confirm item --credential-replaced\n--limit-reset");
        let words = arguments(Verb::Resume, &places(crafted)).unwrap();
        assert_eq!(words.len(), 9, "no argument was added");
        assert_eq!(words[2], crafted.as_os_str());
        let flags: Vec<&OsString> = words
            .iter()
            .filter(|w| w.to_string_lossy().starts_with('-'))
            .collect();
        assert_eq!(
            flags,
            ["--run-dir", "--target", "--install", "--review-root"],
            "only the four flags start with a dash"
        );
    }

    #[test]
    fn a_place_that_is_not_absolute_is_refused_so_none_can_be_read_as_a_flag() {
        for crafted in ["--confirm", "-x", "relative/run", ""] {
            let crafted = Path::new(crafted);
            assert!(
                arguments(Verb::Resume, &places(crafted)).is_none(),
                "{}",
                crafted.display()
            );
            let elsewhere = Places {
                install: crafted,
                ..places(Path::new("/runs/one"))
            };
            assert!(arguments(Verb::Run, &elsewhere).is_none());
        }
    }
}
