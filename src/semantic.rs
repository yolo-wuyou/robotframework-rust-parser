//! Candidates for RF statement lexers (Apache-2.0).
//! Adapted from variables/search.py and parsing/lexer/statementlexers.py.
//! Copyright 2008-2015 Nokia Networks, 2016- Robot Framework Foundation.
//! The adapter commits these types only after checking the active block.

use crate::tokenizer::{Kind, Token, plain_word, whitespace};

/// Unambiguous spelling candidates. The adapter must still check the file
/// context and the active language's mapping before accepting them.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Section {
    Settings,
    Variables,
    Tests,
    Tasks,
    Keywords,
    Comments,
}

/// Recognize a single exact header cell in either format. Leave aliases,
/// singular forms, malformed headers and extra data to Robot Framework.
pub fn section_header(row: &[Token<'_>]) -> Option<(usize, Section)> {
    let mut cells = row.iter().enumerate().filter(|(_, t)| t.kind == Kind::Data);
    let (index, marker) = cells.next()?;
    let section = match marker.value {
        "*** Settings ***" => Section::Settings,
        "*** Variables ***" => Section::Variables,
        "*** Test Cases ***" => Section::Tests,
        "*** Tasks ***" => Section::Tasks,
        "*** Keywords ***" => Section::Keywords,
        "*** Comments ***" => Section::Comments,
        _ => return None,
    };
    cells.next().is_none().then_some((index, section))
}

/// Recognize a whole assignment target, including nested names and items.
/// Delimiters are ASCII, so Unicode names can be scanned as bytes.
pub fn is_assignment(value: &str) -> bool {
    let bytes = value
        .strip_suffix('=')
        .map_or(value, |s| s.trim_end_matches(whitespace))
        .as_bytes();
    let [b'$' | b'@' | b'&', b'{', rest @ ..] = bytes else {
        return false;
    };
    let mut depth = 1usize;
    let mut escaped = false;
    let mut item = false;
    for (i, &byte) in rest.iter().enumerate() {
        let (left, right) = if item { (b'[', b']') } else { (b'{', b'}') };
        if depth == 0 {
            if byte != b'[' {
                return false;
            }
            item = true;
            depth = 1;
        } else if escaped {
            escaped = false;
        } else if byte == b'\\' {
            escaped = true;
        } else if byte == left {
            depth += 1;
        } else if byte == right {
            if i == 0 {
                return false; // Nonempty base, but empty items are valid.
            }
            depth -= 1;
        }
    }
    depth == 0
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Role {
    Assign,
    Keyword,
    Argument,
    Var,
    Variable,
    Option,
    Return,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Syntax {
    Call { keyword: usize },
    Var { name: usize, options: usize },
    Return,
}

/// Positions refer to the original row, including its formatting tokens.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Prediction {
    pub first: usize,
    syntax: Syntax,
}

impl Prediction {
    /// Supply a data-cell index at or after the first significant cell.
    pub fn role(&self, i: usize) -> Role {
        match self.syntax {
            Syntax::Call { keyword } if i < keyword => Role::Assign,
            Syntax::Call { keyword } if i == keyword => Role::Keyword,
            Syntax::Var { .. } if i == self.first => Role::Var,
            Syntax::Var { options, .. } if i >= options => Role::Option,
            Syntax::Var { name, .. } if i == name => Role::Variable,
            Syntax::Return if i == self.first => Role::Return,
            _ => Role::Argument,
        }
    }
}

fn var(row: &[Token<'_>], first: usize) -> Syntax {
    let cells = row
        .iter()
        .enumerate()
        .skip(first + 1)
        .filter(|(_, t)| t.kind == Kind::Data);
    let mut options = row.len();
    let Some((name, token)) = cells.clone().next() else {
        return Syntax::Var {
            name: row.len(),
            options,
        };
    };
    let mut scope = true;
    let mut separator = token.value.starts_with('$');
    // Only a contiguous suffix of distinct recognized names is an option
    // list. RF checks the name cell as well for a malformed VAR.
    for (i, t) in cells.rev() {
        match t.value.split_once('=') {
            Some(("scope", _)) if scope => scope = false,
            Some(("separator", _)) if separator => separator = false,
            _ => break,
        }
        options = i;
    }
    Syntax::Var { name, options }
}

/// Identify a possible body statement. Headers, settings, nested block
/// ownership and inline IF splitting remain RF's responsibility.
pub fn predict(row: &[Token<'_>]) -> Option<Prediction> {
    let mut cells = row.iter().enumerate().filter(|(_, t)| t.kind == Kind::Data);
    let (pos, indent) = cells.next()?;
    if pos > 1 || !indent.value.is_empty() {
        return None;
    }
    let (first, cell) = cells.next()?;
    if row[0].line != cell.line {
        return None;
    }
    let syntax = match cell.value {
        "VAR" => var(row, first),
        "RETURN" => Syntax::Return,
        word if word.starts_with(['$', '@', '&']) => {
            let mut keyword = first;
            if is_assignment(word) {
                keyword = row.len();
                for (i, t) in cells {
                    if !is_assignment(t.value) {
                        if t.value == "IF" {
                            return None;
                        }
                        keyword = i;
                        break;
                    }
                }
            }
            Syntax::Call { keyword }
        }
        word if plain_word(word) => Syntax::Call { keyword: first },
        _ => return None,
    };
    Some(Prediction { first, syntax })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::tokenize;
    use proptest::prelude::*;

    #[test]
    fn exact_header_only() {
        let input =
            "| *** Tasks *** | # note |\n*** Test Cases ***    more\n    *** Keywords ***\n";
        let rows = tokenize(input, false);
        assert_eq!(section_header(&rows[0]), Some((1, Section::Tasks)));
        assert_eq!(section_header(&rows[1]), None);
        assert_eq!(section_header(&rows[2]), None);
        assert_eq!(
            section_header(&tokenize(input, true)[0]),
            Some((0, Section::Tasks))
        );
    }

    #[test]
    fn nested_and_escaped() {
        for value in [
            r"${a\\}",
            r"@{a\}}[x\]]",
            "&{中}[][a[b]] =",
            "${a${b}}\u{1f}=",
        ] {
            assert!(is_assignment(value), "{value}");
        }
        for value in [
            "${}", "%{x}", "${a}==", r"${a\}", "${x}y", "${a}[", "${a}[]x",
        ] {
            assert!(!is_assignment(value), "{value}");
        }
    }

    #[test]
    fn candidates_keep_physical_indices() {
        let rows = tokenize(
            "| | ${x} | Foo | b |\n    VAR    ${name}    scope=test\n",
            false,
        );
        let call = predict(&rows[0]).unwrap();
        assert_eq!(call.first, 3);
        assert_eq!(call.role(3), Role::Assign);
        assert_eq!(call.role(5), Role::Keyword);
        assert_eq!(call.role(7), Role::Argument);
        let declaration = predict(&rows[1]).unwrap();
        assert_eq!(declaration.role(6), Role::Option);
    }

    proptest! {
        #[test]
        fn balanced_items(base in "[a-zA-Z中]{1,24}", suffix in "[0-9🦀]{0,16}") {
            let value = format!("${{{base}}}[x[{suffix}]]");
            prop_assert!(is_assignment(&value));
            prop_assert!(!is_assignment(&value[..value.len() - 1]));
        }
    }
}
