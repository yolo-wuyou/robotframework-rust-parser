//! Robot Framework source text to groups of raw tokens.
#![forbid(unsafe_code)]

pub mod index;
mod tokenizer;
pub use tokenizer::{Kind, Statement, Token, plain_call, statements, tokenize};
mod semantic;
pub use semantic::{Prediction, Role, Section, is_assignment, predict, section_header};
mod batch;
pub use batch::{BatchPool, ordered_map};
#[cfg(feature = "python")]
mod python;
