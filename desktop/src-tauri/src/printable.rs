//! Which characters show: what a name may hold, and how another program's words are made one
//! line a dialog can hold.

use crate::engine::redact_as;

/// Whether `c` shows as itself: not a control or a format character (a joiner, a soft hyphen, a
/// mark that turns text), not a line or paragraph separator, not any space but the plain one, and
/// not a code point with no character. The server holds an operator's name to the same kind of
/// rule by its own Python's table, which can be older: a character newer than that table shows
/// here and is still refused there.
pub fn prints(c: char) -> bool {
    // The language's own table of what prints, asked through its escape: a character that shows
    // is written as itself, and one that does not as a code. After another character, so an
    // accent that joins the letter before it counts as shown, as it is.
    matches!(c, '\\' | '\'' | '"') || format!("a{c}").escape_debug().eq(['a', c])
}

/// The first character of `text` that does not show, as its code: `U+200C`.
pub fn first_hidden(text: &str) -> Option<String> {
    text.chars()
        .find(|c| !prints(*c))
        .map(|c| format!("U+{:04X}", u32::from(c)))
}

/// What stands where a credential or an action token stood.
const WITHHELD: &str = "[withheld]";

/// `text` with every credential, and the token of every operator's address, left out.
fn withheld(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    let redacted = redact_as(text, WITHHELD);
    let mut rest = redacted.as_str();
    while let Some(at) = rest.find("#act=") {
        let from = at + "#act=".len();
        out.push_str(&rest[..from]);
        out.push_str(WITHHELD);
        let after = &rest[from..];
        rest = &after[after.find(char::is_whitespace).unwrap_or(after.len())..];
    }
    out.push_str(rest);
    out
}

/// What another program wrote, as one line of at most `most` characters: what does not show is a
/// space, so nothing in it can break, hide or turn the text around it, and no credential or
/// action token is in it.
pub fn one_line(text: &str, most: usize) -> String {
    let shown: String = text
        .chars()
        .map(|c| if prints(c) { c } else { ' ' })
        .collect();
    let line = withheld(&shown.split_whitespace().collect::<Vec<_>>().join(" "));
    if line.chars().count() <= most {
        return line;
    }
    let mut cut: String = line.chars().take(most).collect();
    cut.push('…');
    cut
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_character_that_does_not_show_is_told_from_one_that_does() {
        for shows in [
            'a', 'Å', 'é', '\u{301}', ' ', '-', '\'', '"', '\\', '你', 'ی', '😀',
        ] {
            assert!(prints(shows), "{shows:?} shows");
        }
        for hidden in [
            '\n',
            '\t',
            '\u{0}',
            '\u{85}',
            '\u{A0}',
            '\u{AD}',
            '\u{61C}',
            '\u{200B}',
            '\u{200C}',
            '\u{200D}',
            '\u{202E}',
            '\u{2028}',
            '\u{2029}',
            '\u{2060}',
            '\u{3000}',
            '\u{FEFF}',
            '\u{E000}',
            '\u{E0041}',
            '\u{FFFF}',
        ] {
            assert!(!prints(hidden), "{hidden:?} does not show");
        }
        assert_eq!(first_hidden("a\u{200C}b\u{AD}").as_deref(), Some("U+200C"));
        assert_eq!(first_hidden("Ada Lovelace"), None);
    }

    #[test]
    fn another_program_s_words_become_one_line_that_hides_nothing_and_holds_no_secret() {
        assert_eq!(one_line("a\n\n  b\tc\u{202E}d", 80), "a b c d");
        assert_eq!(one_line("0123456789", 4), "0123…");
        assert_eq!(one_line("0123", 4), "0123");
        let token = format!("sk-ant-oat01-{}", "t".repeat(60));
        let said = one_line(
            &format!("env {token} at http://127.0.0.1:5000/#act=made-up-token end"),
            400,
        );
        assert_eq!(
            said,
            "env [withheld] at http://127.0.0.1:5000/#act=[withheld] end"
        );
        // Cut to its length only after what is secret is gone, so no part of one is left.
        assert!(!one_line(&token, 20).contains("sk-ant"));
    }
}
