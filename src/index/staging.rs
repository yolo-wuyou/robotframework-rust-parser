//! One scratch handle per pending update, opened lazily in an explicit directory.
//! Slots describe internally encoded payloads, never paths in the source tree.
use super::{Payload, Snapshot};
use lz4_flex::block;
use std::collections::HashMap;
use std::fs::File;
use std::io::{self, Read, Seek, SeekFrom, Write};
use std::path::PathBuf;
use std::sync::Arc;

#[derive(Clone, Copy)]
struct Span {
    offset: u64,
    length: usize,
}

pub(crate) struct Stage {
    directory: PathBuf,
    remaining: usize,
    file: Option<File>,
    slots: HashMap<usize, Span>,
    written: u64,
}

impl Stage {
    pub(crate) fn new(directory: PathBuf, limit: usize) -> Self {
        Self {
            directory,
            remaining: limit,
            file: None,
            slots: HashMap::new(),
            written: 0,
        }
    }

    pub(crate) fn written(&self) -> u64 {
        self.written
    }

    // Called once per newly read payload, sequentially, before any replay.
    pub(crate) fn capture(&mut self, i: usize, payload: &Payload) -> io::Result<bool> {
        let length = payload.stored();
        if length <= self.remaining {
            self.remaining -= length;
            return Ok(false);
        }
        if self.file.is_none() {
            self.file = Some(tempfile::tempfile_in(&self.directory)?);
        }
        let encoded = match payload {
            Payload::Raw(bytes) => &**bytes,
            Payload::Compressed(packed) => &*packed.data,
        };
        let offset = self.written;
        let end = offset
            .checked_add(length as u64)
            .ok_or(io::ErrorKind::InvalidData)?;
        self.file.as_mut().unwrap().write_all(encoded)?;
        self.slots.insert(i, Span { offset, length });
        self.written = end;
        Ok(true)
    }

    fn load(&mut self, i: usize, size: usize) -> io::Result<Vec<u8>> {
        let slot = self.slots.get(&i).ok_or(io::ErrorKind::InvalidInput)?;
        let file = self.file.as_mut().ok_or(io::ErrorKind::NotFound)?;
        file.seek(SeekFrom::Start(slot.offset))?;
        let mut encoded = vec![0; slot.length];
        file.read_exact(&mut encoded)?;
        if slot.length == size {
            return Ok(encoded);
        }
        // Decode fallibly at the I/O boundary. Never pass bytes read off
        // disk to the infallible in-memory path.
        let raw = block::decompress(&encoded, size)
            .map_err(|_| io::Error::from(io::ErrorKind::InvalidData))?;
        if raw.len() != size {
            return Err(io::ErrorKind::InvalidData.into());
        }
        Ok(raw)
    }

    pub(crate) fn replay(&mut self, pending: &Snapshot, i: usize) -> io::Result<Vec<u8>> {
        let entry = pending.entries.get(i).ok_or(io::ErrorKind::InvalidInput)?;
        self.load(i, entry.size)
    }

    // Always consume the handle, even if one promotion fails. Only a pending
    // snapshot is modified. The committed snapshot is never involved.
    pub(crate) fn finish(mut self, pending: &mut Snapshot, limit: usize) -> io::Result<()> {
        if self.slots.is_empty() {
            pending.trim(limit);
            return Ok(());
        }
        let keep = pending.select(limit, |i| self.slots.get(&i).map(|slot| slot.length));
        for (i, entry) in pending.entries.iter_mut().enumerate() {
            if keep[i] && entry.bytes.is_none() {
                let stored = self.slots[&i].length;
                let payload = Payload::new(self.load(i, entry.size)?);
                if payload.stored() != stored {
                    return Err(io::ErrorKind::InvalidData.into());
                }
                entry.bytes = Some(Arc::new(payload));
                pending.stored_bytes += stored;
                pending.evicted_files -= 1;
            }
        }
        debug_assert!(pending.stored_bytes <= limit);
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::index::{Change, ScanError};
    use std::sync::atomic::{AtomicUsize, Ordering};

    #[derive(Debug)]
    struct Failure;
    impl From<ScanError> for Failure {
        fn from(_: ScanError) -> Self {
            Self
        }
    }

    #[test]
    fn reads_sources_once_across_windows_and_restores_the_winner() {
        for threads in [1, 4] {
            let dir = tempfile::tempdir().unwrap();
            let calls: Vec<_> = (0..19).map(|_| AtomicUsize::new(0)).collect();
            let paths = || {
                (0..19)
                    .map(|i| PathBuf::from(i.to_string()))
                    .collect::<Vec<_>>()
            };
            let source = |i| {
                if i == 18 {
                    vec![b'a'; 16000]
                } else {
                    vec![i as u8; 180]
                }
            };
            let mut stage = Stage::new(dir.path().into(), 180);
            let mut rows = vec![vec![18]; 19];
            rows[18].clear();
            let mut pending = Snapshot::default()
                .scan_graph::<Failure>(
                    paths(),
                    rows.clone(),
                    &[],
                    threads,
                    |p| {
                        let i: usize = p.to_str().unwrap().parse().unwrap();
                        assert_eq!(calls[i].fetch_add(1, Ordering::SeqCst), 0);
                        Ok(source(i))
                    },
                    Some(&mut |i, bytes| stage.capture(i, bytes).map_err(|_| Failure)),
                )
                .unwrap()
                .next;
            assert_eq!(pending.stored_bytes(), 180);
            assert!(stage.written() > 180 * 17);
            for i in 1..19 {
                assert_eq!(stage.replay(&pending, i).unwrap(), source(i));
            }
            stage.finish(&mut pending, 180).unwrap();
            assert_eq!(pending.bytes(18), Some(source(18).as_slice()));
            assert_eq!(pending.evicted_files(), 18);
            assert_eq!(dir.path().read_dir().unwrap().count(), 0);
            let again = pending
                .scan_graph::<ScanError>(
                    paths(),
                    rows,
                    &[],
                    threads,
                    |p| Ok(source(p.to_str().unwrap().parse().unwrap())),
                    None,
                )
                .unwrap();
            assert_eq!(
                again.changed,
                (0..18)
                    .map(|i| (i, Change::Invalidated))
                    .collect::<Vec<_>>()
            );
            assert!(calls.iter().all(|n| n.load(Ordering::SeqCst) == 1));
        }
    }

    #[test]
    fn short_replay_and_failed_promotion_close_handle() {
        let dir = tempfile::tempdir().unwrap();
        let mut stage = Stage::new(dir.path().into(), 0);
        let paths = vec![PathBuf::from("one")];
        let mut pending = Snapshot::default()
            .scan_graph::<Failure>(
                paths,
                vec![],
                &[],
                1,
                |_| Ok(vec![0; 32]),
                Some(&mut |i, bytes| stage.capture(i, bytes).map_err(|_| Failure)),
            )
            .unwrap()
            .next;
        stage.file.as_mut().unwrap().set_len(4).unwrap();
        assert_eq!(
            stage.replay(&pending, 0).unwrap_err().kind(),
            io::ErrorKind::UnexpectedEof
        );
        assert_eq!(
            stage.finish(&mut pending, 32).unwrap_err().kind(),
            io::ErrorKind::UnexpectedEof
        );
        assert_eq!(dir.path().read_dir().unwrap().count(), 0);
    }
}
