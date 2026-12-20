//! Immutable, in-process snapshots of complete file manifests.
//! All comparisons are byte-exact. No timestamps, hash collisions or AST aliasing.
use lz4_flex::block;
use rayon::prelude::*;
use std::borrow::Cow;
use std::collections::{HashMap, VecDeque};
use std::io;
use std::path::{Path, PathBuf};
use std::sync::{Arc, OnceLock};

#[derive(Debug, PartialEq, Eq, Clone, Copy)]
pub enum Change {
    Added,
    Modified,
    Invalidated,
}

#[derive(Debug)]
pub enum ScanError {
    Invalid(&'static str),
    Pool(String),
    Read(usize, io::Error),
}

const PACK_THRESHOLD: usize = 2048;
const ABSENT: usize = usize::MAX;

// Only bytes produced in this process are decompressed. No external frames
// or sizes are accepted. Small or weakly compressible sources stay verbatim.
struct Packed {
    data: Box<[u8]>,
    size: usize,
    // A Rust caller may ask for a borrowed slice with the snapshot lifetime.
    // Python reads owned bytes and never populates this cache.
    borrowed: OnceLock<Vec<u8>>,
}

impl Packed {
    fn decode(&self) -> Vec<u8> {
        block::decompress(&self.data, self.size).expect("in-memory LZ4 round trip")
    }
}

enum Payload {
    Raw(Box<[u8]>),
    Compressed(Box<Packed>),
}

impl Payload {
    fn new(raw: Vec<u8>) -> Self {
        let size = raw.len();
        if (PACK_THRESHOLD..=64 * 1024 * 1024).contains(&size) {
            let encoded = block::compress(&raw);
            if encoded.len() <= size - size / 8 {
                return Self::Compressed(Box::new(Packed {
                    data: encoded.into_boxed_slice(),
                    size,
                    borrowed: OnceLock::new(),
                }));
            }
        }
        Self::Raw(raw.into_boxed_slice())
    }

    fn size(&self) -> usize {
        match self {
            Self::Raw(raw) => raw.len(),
            Self::Compressed(packed) => packed.size,
        }
    }

    fn stored(&self) -> usize {
        match self {
            Self::Raw(raw) => raw.len(),
            Self::Compressed(packed) => packed.data.len(),
        }
    }

    fn content(&self) -> Cow<'_, [u8]> {
        match self {
            Self::Raw(raw) => Cow::Borrowed(raw),
            Self::Compressed(packed) => match packed.borrowed.get() {
                Some(decoded) => Cow::Borrowed(decoded),
                None => Cow::Owned(packed.decode()),
            },
        }
    }

    fn matches(&self, raw: &[u8]) -> bool {
        self.size() == raw.len() && self.content().as_ref() == raw
    }

    fn as_slice(&self) -> &[u8] {
        match self {
            Self::Raw(raw) => raw,
            Self::Compressed(packed) => packed.borrowed.get_or_init(|| packed.decode()),
        }
    }
}

struct Entry {
    path: Box<Path>,
    bytes: Arc<Payload>,
}

// Dependency numbers belong to a single snapshot. Translate them through
// the path mapping before comparison, including after insertions and removals.
#[derive(Default)]
struct Graph(Vec<Vec<usize>>);

impl Graph {
    fn new(mut rows: Vec<Vec<usize>>, n: usize) -> Result<Self, ScanError> {
        if !rows.is_empty() && rows.len() != n {
            return Err(ScanError::Invalid("expected one dependency row per file"));
        }
        for row in &mut rows {
            if row.iter().any(|i| *i >= n) {
                return Err(ScanError::Invalid("dependency outside manifest"));
            }
            row.sort_unstable();
            row.dedup();
        }
        if rows.iter().all(Vec::is_empty) {
            rows = Vec::new();
        }
        Ok(Self(rows))
    }

    fn row(&self, i: usize) -> &[usize] {
        self.0.get(i).map_or(&[], Vec::as_slice)
    }

    fn changed(&self, i: usize, old: &Self, previous: &[usize]) -> bool {
        let a = self.row(i);
        let b = old.row(previous[i]);
        a.len() != b.len()
            || a.iter()
                .any(|&dep| b.binary_search(&previous[dep]).is_err())
    }

    fn propagate(&self, changes: &mut [Option<Change>]) {
        if self.0.is_empty() || changes.iter().all(Option::is_some) {
            return;
        }
        let mut queue: VecDeque<_> = changes
            .iter()
            .enumerate()
            .filter_map(|(i, c)| c.map(|_| i))
            .collect();
        if queue.is_empty() {
            return;
        }
        // Only construct reverse edges for a partially invalidated snapshot.
        let mut users = vec![Vec::new(); changes.len()];
        for (i, targets) in self.0.iter().enumerate() {
            if changes[i].is_none() {
                for &target in targets {
                    users[target].push(i);
                }
            }
        }
        while let Some(index) = queue.pop_front() {
            for &user in &users[index] {
                if changes[user].is_none() {
                    changes[user] = Some(Change::Invalidated);
                    queue.push_back(user);
                }
            }
        }
    }
}

/// All paths refer to the last successful update, in manifest order.
#[derive(Default)]
pub struct Snapshot {
    entries: Vec<Entry>,
    byte_count: usize,
    stored_bytes: usize,
    graph: Graph,
}

pub struct Refresh {
    pub next: Snapshot,
    pub removed: Vec<PathBuf>,
    pub changed: Vec<(usize, Change)>,
}

impl Snapshot {
    pub fn len(&self) -> usize {
        self.entries.len()
    }

    pub fn is_empty(&self) -> bool {
        self.entries.is_empty()
    }

    pub fn byte_count(&self) -> usize {
        self.byte_count
    }

    /// Total payload length after encoding. Excludes paths and allocation overhead.
    pub fn stored_bytes(&self) -> usize {
        self.stored_bytes
    }

    /// Access without retaining a second copy of a compressed file.
    pub fn content(&self, index: usize) -> Option<Cow<'_, [u8]>> {
        self.entries.get(index).map(|e| e.bytes.content())
    }

    /// Borrow the uncompressed data. Compressed entries keep the decoded
    /// buffer alive for the lifetime of the shared payload after this call.
    pub fn bytes(&self, index: usize) -> Option<&[u8]> {
        self.entries.get(index).map(|e| e.bytes.as_slice())
    }

    /// Each edge is (consumer, dependency) in the current manifest. Reordering
    /// paths never invalidates a dependency. The caller commits by adopting next.
    pub fn scan(
        &self,
        paths: Vec<PathBuf>,
        edges: &[(usize, usize)],
        forced: &[usize],
        threads: usize,
    ) -> Result<Refresh, ScanError> {
        self.scan_with(paths, edges, forced, threads, |path| std::fs::read(path))
    }

    fn scan_with(
        &self,
        paths: Vec<PathBuf>,
        edges: &[(usize, usize)],
        forced: &[usize],
        threads: usize,
        read: impl Fn(&Path) -> io::Result<Vec<u8>> + Sync,
    ) -> Result<Refresh, ScanError> {
        let mut rows = if edges.is_empty() {
            Vec::new()
        } else {
            vec![Vec::new(); paths.len()]
        };
        for &(user, dependency) in edges {
            if user >= paths.len() {
                return Err(ScanError::Invalid("dependency outside manifest"));
            }
            rows[user].push(dependency);
        }
        self.scan_graph(paths, rows, forced, threads, read)
    }

    pub(crate) fn scan_graph(
        &self,
        paths: Vec<PathBuf>,
        rows: Vec<Vec<usize>>,
        forced: &[usize],
        threads: usize,
        read: impl Fn(&Path) -> io::Result<Vec<u8>> + Sync,
    ) -> Result<Refresh, ScanError> {
        if threads == 0 {
            return Err(ScanError::Invalid("threads must be positive"));
        }
        let n = paths.len();
        let mut current = HashMap::with_capacity(n);
        for (i, path) in paths.iter().enumerate() {
            if current.insert(path.as_path(), i).is_some() {
                return Err(ScanError::Invalid("duplicate path in manifest"));
            }
        }
        let mut removed = Vec::new();
        let mut previous = vec![ABSENT; n];
        for (old, entry) in self.entries.iter().enumerate() {
            if let Some(&i) = current.get(entry.path.as_ref()) {
                previous[i] = old;
            } else {
                removed.push(entry.path.to_path_buf());
            }
        }
        drop(current);
        let graph = Graph::new(rows, n)?;
        let mut changes = vec![None; n];
        for &i in forced {
            if i >= n {
                return Err(ScanError::Invalid("invalidation outside manifest"));
            }
            changes[i] = Some(Change::Invalidated);
        }

        let read_one = |(i, path): (usize, PathBuf)| {
            let raw = read(&path)?;
            let (bytes, change) = match self.entries.get(previous[i]) {
                Some(old) if old.bytes.matches(&raw) => {
                    let invalid = graph.changed(i, &self.graph, &previous);
                    (
                        Arc::clone(&old.bytes),
                        invalid.then_some(Change::Invalidated),
                    )
                }
                Some(_) => (Arc::new(Payload::new(raw)), Some(Change::Modified)),
                None => (Arc::new(Payload::new(raw)), Some(Change::Added)),
            };
            Ok::<_, io::Error>((
                Entry {
                    path: path.into_boxed_path(),
                    bytes,
                },
                change,
            ))
        };
        // Keep all errors in manifest order, regardless of I/O completion order.
        let reads: Vec<_> = if threads == 1 || n < 2 {
            paths.into_iter().enumerate().map(read_one).collect()
        } else {
            let pool = rayon::ThreadPoolBuilder::new()
                .num_threads(threads.min(n))
                .build()
                .map_err(|e| ScanError::Pool(e.to_string()))?;
            pool.install(|| paths.into_par_iter().enumerate().map(read_one).collect())
        };
        let mut entries = Vec::with_capacity(n);
        let mut byte_count = 0;
        let mut stored_bytes = 0;
        for (i, result) in reads.into_iter().enumerate() {
            let (entry, kind) = result.map_err(|e| ScanError::Read(i, e))?;
            if kind.is_some() {
                changes[i] = kind;
            }
            byte_count += entry.bytes.size();
            stored_bytes += entry.bytes.stored();
            entries.push(entry);
        }
        graph.propagate(&mut changes);
        let changed = changes
            .into_iter()
            .enumerate()
            .filter_map(|(i, kind)| kind.map(|k| (i, k)))
            .collect();
        Ok(Refresh {
            next: Snapshot {
                entries,
                byte_count,
                stored_bytes,
                graph,
            },
            removed,
            changed,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use proptest::prelude::*;

    fn paths(n: usize) -> Vec<PathBuf> {
        (0..n).map(|i| PathBuf::from(i.to_string())).collect()
    }

    #[test]
    fn compression_preserves_bytes_without_retaining_a_decoded_copy() {
        let raw = b"    Log    hello world\r\n".repeat(2048);
        let first = Snapshot::default()
            .scan_with(paths(1), &[], &[], 1, |_| Ok(raw.clone()))
            .unwrap()
            .next;
        assert!(first.stored_bytes() < first.byte_count() / 4);
        assert_eq!(first.content(0).unwrap().as_ref(), raw);
        let Payload::Compressed(packed) = &*first.entries[0].bytes else {
            panic!("expected compression")
        };
        assert!(packed.borrowed.get().is_none());
        let mut modified = raw.clone();
        modified[400] ^= 1;
        let second = first
            .scan_with(paths(1), &[], &[], 1, |_| Ok(modified.clone()))
            .unwrap();
        assert_eq!(second.changed, [(0, Change::Modified)]);
        assert_eq!(first.bytes(0), Some(raw.as_slice()));
        assert_eq!(second.next.bytes(0), Some(modified.as_slice()));
        assert!(first.content(1).is_none());
    }

    #[test]
    fn numbered_dependencies_follow_paths_through_reordering_and_replacement() {
        let read = |_: &Path| Ok(vec![1]);
        let initial = Snapshot::default()
            .scan_with(paths(4), &[(0, 1), (0, 2), (2, 1), (3, 0)], &[], 1, read)
            .unwrap()
            .next;
        let mut reversed = paths(4);
        reversed.reverse();
        let edges = [(3, 1), (3, 2), (1, 2), (0, 3), (3, 1)];
        let next = initial
            .scan_with(reversed.clone(), &edges, &[], 4, read)
            .unwrap();
        assert!(next.changed.is_empty());
        reversed[2] = PathBuf::from("replacement");
        let changed = next.next.scan_with(reversed, &edges, &[], 4, read).unwrap();
        assert_eq!(changed.removed, [PathBuf::from("1")]);
        assert_eq!(
            changed.changed,
            [
                (0, Change::Invalidated),
                (1, Change::Invalidated),
                (2, Change::Added),
                (3, Change::Invalidated)
            ]
        );
    }

    #[test]
    fn parallel_errors_are_in_manifest_order() {
        let index = Snapshot::default();
        let result = index.scan_with(paths(7), &[], &[], 4, |p| {
            if p == Path::new("0") {
                Ok(vec![])
            } else {
                Err(io::ErrorKind::NotFound.into())
            }
        });
        assert!(matches!(result, Err(ScanError::Read(1, _))));
        assert!(index.is_empty());
        assert!(index.scan(paths(0), &[], &[1], 1).is_err());
        assert!(index.scan(paths(0), &[(2, 1)], &[], 1).is_err());
        assert!(index.scan(paths(0), &[], &[], 0).is_err());
    }

    #[test]
    fn reuse_is_exact_and_local() {
        let first = Snapshot::default()
            .scan_with(paths(3), &[], &[], 1, |_| Ok(vec![1]))
            .unwrap()
            .next;
        let next = first
            .scan_with(paths(2), &[], &[], 2, |p| {
                Ok(vec![if p == Path::new("1") { 2 } else { 1 }])
            })
            .unwrap();
        assert_eq!(next.changed, [(1, Change::Modified)]);
        assert_eq!(next.removed, [PathBuf::from("2")]);
        assert!(Arc::ptr_eq(
            &first.entries[0].bytes,
            &next.next.entries[0].bytes
        ));
        assert_eq!(first.bytes(1), Some(&[1][..]));
        assert_eq!(next.next.bytes(1), Some(&[2][..]));
        assert_eq!(next.next.byte_count(), 2);
    }

    proptest! {
        #[test]
        fn arbitrary_payload_round_trip(bytes in prop::collection::vec(any::<u8>(), 0..5000)) {
            let stored = Payload::new(bytes.clone());
            prop_assert!(stored.stored() <= bytes.len());
            prop_assert!(stored.matches(&bytes));
            prop_assert_eq!(stored.as_slice(), bytes);
        }

        #[test]
        fn propagation_matches_fixed_point(
            edges in prop::collection::vec((0_usize..16, 0_usize..16), 0..80),
            seed in 0_usize..16,
        ) {
            let load = |_: &Path| Ok(vec![42]);
            let initial = Snapshot::default().scan_with(paths(16), &edges, &[], 1, load).unwrap().next;
            let result = initial.scan_with(paths(16), &edges, &[seed], 1, load).unwrap();
            let mut affected = [false; 16];
            affected[seed] = true;
            for _ in 0..16 {
                for &(user, target) in &edges {
                    affected[user] |= affected[target];
                }
            }
            let expected: Vec<_> = (0..16).filter(|&i| affected[i])
                .map(|i| (i, Change::Invalidated)).collect();
            prop_assert_eq!(result.changed, expected);
        }
    }
}
