//! Lexical rules adapted from Robot Framework tokenizer.py (Apache-2.0).
//! Copyright 2008-2015 Nokia Networks, 2016- Robot Framework Foundation.
//! Reimplemented as a borrowing scanner without regular expressions.

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Kind {
    Data,
    Separator,
    Comment,
    Continuation,
    Eol,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Token<'a> {
    pub kind: Kind,
    pub value: &'a str,
    pub line: usize,
    /// Zero-based Python code point offset, not a byte index.
    pub column: usize,
}

pub type Statement<'a> = Vec<Token<'a>>;

fn whitespace(c: char) -> bool {
    c.is_whitespace() || matches!(c, '\u{1c}'..='\u{1f}')
}

/// Like str.splitlines(keepends=True), including Python's additional line breaks.
fn lines(mut input: &str) -> impl Iterator<Item = &str> {
    std::iter::from_fn(move || {
        if input.is_empty() {
            return None;
        }
        let mut end = input.len();
        for (i, c) in input.char_indices() {
            if matches!(
                c,
                '\n' | '\r' | '\x0b' | '\x0c' | '\x1c'
                    ..='\x1e' | '\u{85}' | '\u{2028}' | '\u{2029}'
            ) {
                end = i + c.len_utf8();
                if c == '\r' && input.as_bytes().get(end) == Some(&b'\n') {
                    end += 1;
                }
                break;
            }
        }
        let (line, rest) = input.split_at(end);
        input = rest;
        Some(line)
    })
}

struct Row<'a> {
    tokens: Statement<'a>,
    line: usize,
    column: usize,
    data_only: bool,
}

impl<'a> Row<'a> {
    fn push(&mut self, kind: Kind, value: &'a str) {
        if !self.data_only || kind == Kind::Data {
            self.tokens.push(Token {
                kind,
                value,
                line: self.line,
                column: self.column,
            });
        }
        self.column += value.chars().count();
    }

    fn spaces(&mut self, text: &'a str) {
        let mut start = 0;
        let mut chars = text.char_indices().peekable();
        while let Some((i, c)) = chars.next() {
            if !whitespace(c) {
                continue;
            }
            let mut end = i + c.len_utf8();
            while let Some((j, next)) = chars.next_if(|(_, v)| whitespace(*v)) {
                end = j + next.len_utf8();
            }
            if c == '\t' || end > i + c.len_utf8() {
                self.push(Kind::Data, &text[start..i]);
                self.push(Kind::Separator, &text[i..end]);
                start = end;
            }
        }
        self.push(Kind::Data, &text[start..]);
    }

    fn pipes(&mut self, text: &'a str) {
        // Each match starts a fresh search. Adjacent pipes can delimit an empty cell.
        let mut chars = text.char_indices().peekable();
        let mut space = None;
        let mut start = 0;
        while let Some((i, c)) = chars.next() {
            if whitespace(c) {
                space.get_or_insert(i);
                continue;
            }
            if c == '|'
                && (start == i || space.is_some())
                && chars.peek().is_none_or(|(_, next)| whitespace(*next))
            {
                let sep = space.unwrap_or(i);
                if i != 0 {
                    self.push(Kind::Data, &text[start..sep]);
                }
                start = i + 1;
                while let Some((j, next)) = chars.next_if(|(_, v)| whitespace(*v)) {
                    start = j + next.len_utf8();
                }
                self.push(Kind::Separator, &text[sep..start]);
            }
            space = None;
        }
        self.push(Kind::Data, &text[start..]);
    }

    /// Resolve comments, continuations and empty cells before stitching logical rows.
    fn finish(mut self) -> (Statement<'a>, bool) {
        let mut comments = false;
        let mut continues = false;
        let mut has_data = false;
        let mut keep_until = 0;
        for (i, token) in self.tokens.iter_mut().enumerate() {
            if token.kind != Kind::Data {
                continue;
            }
            let v = if i == 0 {
                token.value.trim_start_matches(whitespace)
            } else {
                token.value
            };
            if comments || v.starts_with('#') {
                token.kind = Kind::Comment;
                comments = true;
            } else if !has_data && !continues && v == "..." {
                token.kind = Kind::Continuation;
                continues = true;
            } else if !v.is_empty() {
                has_data = true;
                keep_until = i + 1;
            }
        }
        let mut leading = continues;
        let mut index = 0;
        self.tokens.retain(|token| {
            let trailing = index >= keep_until;
            index += 1;
            if token.kind == Kind::Continuation {
                leading = false;
            }
            token.kind == Kind::Eol || !token.value.is_empty() || (!leading && !trailing)
        });
        if continues && !has_data {
            let i = self
                .tokens
                .iter()
                .position(|t| t.kind == Kind::Continuation)
                .expect("continuation has a non-empty value");
            let cont = self.tokens[i];
            self.tokens.insert(
                i + 1,
                Token {
                    kind: Kind::Data,
                    value: "",
                    line: self.line,
                    column: cont.column + cont.value.chars().count(),
                },
            );
        }
        if self.data_only && (comments || continues) {
            self.tokens.retain(|t| t.kind == Kind::Data);
        }
        (self.tokens, has_data && !continues)
    }
}

/// Tokenize raw Unicode text. Even empty input produces one logical statement.
pub fn tokenize(source: &str, data_only: bool) -> Vec<Statement<'_>> {
    statements(source, data_only).collect()
}

/// Iterate without retaining earlier rows of large files.
pub fn statements(source: &str, data_only: bool) -> impl Iterator<Item = Statement<'_>> {
    let mut physical = lines(source).enumerate().fuse();
    let mut current = Vec::new();
    let mut finished = false;
    std::iter::from_fn(move || {
        if finished {
            return None;
        }
        for (index, line) in physical.by_ref() {
            let mut row = Row {
                tokens: Vec::with_capacity(if data_only { 4 } else { 8 }),
                line: index + 1,
                column: 0,
                data_only,
            };
            let text = line.trim_end_matches(whitespace);
            if text.starts_with('|') && text[1..].chars().next().is_none_or(whitespace) {
                row.pipes(text);
            } else {
                row.spaces(text);
            }
            if !data_only {
                row.push(Kind::Eol, &line[text.len()..]);
            }
            let (tokens, starts_new) = row.finish();
            if current.is_empty() {
                current = tokens;
            } else if starts_new {
                return Some(std::mem::replace(&mut current, tokens));
            } else {
                current.extend(tokens);
            }
        }
        finished = true;
        Some(std::mem::take(&mut current))
    })
}

/// Index of a possible plain call after indentation. The adapter must still
/// check the surrounding test/keyword block and resolve templates after lexing.
pub fn plain_call(row: &Statement<'_>) -> Option<usize> {
    let mut cells = row.iter().enumerate().filter(|(_, t)| t.kind == Kind::Data);
    if !cells.next()?.1.value.is_empty() {
        return None;
    }
    let (i, cell) = cells.next()?;
    let word = cell.value;
    if word.is_empty()
        || word.starts_with(['[', '$', '@', '&'])
        || matches!(
            word,
            "FOR"
                | "IF"
                | "TRY"
                | "WHILE"
                | "GROUP"
                | "VAR"
                | "RETURN"
                | "END"
                | "ELSE"
                | "ELSE IF"
                | "EXCEPT"
                | "FINALLY"
                | "BREAK"
                | "CONTINUE"
        )
    {
        None
    } else {
        Some(i)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use proptest::prelude::*;

    #[test]
    fn column_counts_code_points() {
        let a = tokenize("🦀中  b\r\n...\n", false);
        assert_eq!(a.len(), 1);
        assert_eq!(a[0][2].column, 4);
        assert_eq!(a[0][3].value, "\r\n");
        assert_eq!(a[0][5].value, "");
        assert_eq!(a[0][5].column, 3);
    }

    #[test]
    fn adjacent_pipe_cells_and_comments() {
        let a = tokenize("| | Log | | b | # ignored |\n", true);
        assert_eq!(
            a[0].iter().map(|t| t.value).collect::<Vec<_>>(),
            ["", "Log", "", "b"]
        );
        assert_eq!(plain_call(&a[0]), Some(1));
        assert_eq!(plain_call(&tokenize("    IF    true", false)[0]), None);
    }

    proptest! {
        #[test]
        fn lossless(input in "[a-zA-Z0-9 \t\r\n\u{1c}\u{1f}\u{a0}#|.中🦀]{0,512}") {
            let groups = tokenize(&input, false);
            let restored: String = groups.iter().flatten().map(|t| t.value).collect();
            prop_assert_eq!(restored, input);
        }

        #[test]
        fn offsets_match_slices(input in ".{0,160}") {
            let physical: Vec<_> = lines(&input).collect();
            for t in tokenize(&input, false).into_iter().flatten() {
                let s: String = physical[t.line-1].chars().skip(t.column).take(t.value.chars().count()).collect();
                prop_assert_eq!(s, t.value);
            }
        }
    }
}
