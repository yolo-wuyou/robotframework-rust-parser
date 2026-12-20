//! In-process snapshots of complete file manifests. Retained inputs use exact
//! comparisons. Evicted inputs can never produce a cache hit.
use lz4_flex::block;
use rayon::prelude::*;
use std::borrow::Cow;
use std::collections::{HashMap, VecDeque};
use std::io;
use std::path::{Path, PathBuf};
use std::sync::{Arc, OnceLock};

#[cfg(any(test, feature = "python"))]
pub(crate) mod staging;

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
pub(crate) struct Packed {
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

pub(crate) enum Payload {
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

type Spill<'a, E> = dyn FnMut(usize, &Payload) -> Result<bool, E> + 'a;

// A worker may accumulate a small prefix, then at most one input of
// arbitrary size. Charge actual lengths, never a stat or an old snapshot.
// Limit the count too, including empty files with zero byte cost.
const PREFIX_BYTES: usize = 8 * 1024;
const MAX_BATCH_FILES: usize = 128;

struct Scanned {
    path: PathBuf,
    size: usize,
    bytes: Arc<Payload>,
    kind: Option<Change>,
    fresh: bool,
}

fn scan_staged<E>(
    pool: &rayon::ThreadPool,
    paths: Vec<PathBuf>,
    read: impl Fn((usize, PathBuf)) -> io::Result<Scanned> + Sync,
    mut accept: impl FnMut(io::Result<Scanned>) -> Result<(), E>,
) -> Result<(), E> {
    let mut left = paths.len();
    let items = std::sync::Mutex::new(paths.into_iter().enumerate());
    let mut ordered = Vec::new();
    while left > 0 {
        let batches = pool.broadcast(|_| {
            let mut batch = Vec::new();
            let mut remaining = PREFIX_BYTES;
            for _ in 0..MAX_BATCH_FILES {
                // Release the iterator lock before I/O, comparison or encoding.
                let item = items.lock().unwrap().next();
                let Some((i, path)) = item else { break };
                let result = read((i, path));
                let size = result.as_ref().map_or(remaining, |file| file.size);
                batch.push((i, result));
                if size >= remaining {
                    break;
                }
                remaining -= size;
            }
            batch
        });
        ordered.extend(batches.into_iter().flatten());
        // The claimed indices are a contiguous prefix. Restore manifest order
        // for error reporting, budget allocation and all visible events.
        ordered.sort_unstable_by_key(|(i, _)| *i);
        left -= ordered.len();
        for (_, result) in ordered.drain(..) {
            accept(result)?;
        }
    }
    Ok(())
}

struct Entry {
    path: Box<Path>,
    size: usize,
    bytes: Option<Arc<Payload>>,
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
    evicted_files: usize,
    rebuild_ns: Option<Vec<u64>>,
    graph: Graph,
}

pub struct Refresh {
    pub next: Snapshot,
    pub removed: Vec<PathBuf>,
    pub changed: Vec<(usize, Change)>,
}

impl Snapshot {
    #[cfg(any(test, feature = "python"))]
    pub(crate) fn with_timing(timed: bool) -> Self {
        Self {
            rebuild_ns: timed.then(Vec::new),
            ..Self::default()
        }
    }

    #[cfg(any(test, feature = "python"))]
    pub(crate) fn measurements(&self) -> &[u64] {
        self.rebuild_ns.as_deref().unwrap_or_default()
    }

    #[cfg(any(test, feature = "python"))]
    pub(crate) fn record(&mut self, index: usize, ns: u64) -> Option<()> {
        *self.rebuild_ns.as_mut()?.get_mut(index)? = ns.max(1);
        Some(())
    }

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

    /// Number of manifest members with metadata but no retained payload.
    pub fn evicted_files(&self) -> usize {
        self.evicted_files
    }

    /// Limit encoded payloads without dropping manifest identities or edges.
    /// Apply after consuming Refresh events. The next scan will invalidate
    /// same-size misses, even for a byte-identical file. No disk spill.
    pub fn trim(&mut self, limit: usize) {
        if self.stored_bytes > limit {
            self.select(limit, |_| None);
        }
    }

    // Rank all available inputs, including those staged outside RAM. The
    // empty payload is always a hit and does not participate in division.
    fn select(&mut self, limit: usize, staged: impl Fn(usize) -> Option<usize>) -> Vec<bool> {
        let mut users = vec![0usize; self.len()];
        for row in &self.graph.0 {
            for &target in row {
                users[target] += 1;
            }
        }
        let mut order = Vec::with_capacity(self.len());
        let mut keep = vec![false; self.len()];
        for (i, entry) in self.entries.iter().enumerate() {
            let size = entry
                .bytes
                .as_ref()
                .map(|p| p.stored())
                .or_else(|| staged(i));
            if let Some(bytes) = size {
                if bytes == 0 {
                    keep[i] = true;
                } else if bytes <= limit {
                    order.push((i, bytes));
                }
            }
        }
        // Compare measured ns/byte as exact integer cross-products. With no
        // timings the order is identical to 0.7: fanout, size, position.
        order.sort_unstable_by(|&(i, a), &(j, b)| {
            users[j]
                .cmp(&users[i])
                .then_with(|| match &self.rebuild_ns {
                    Some(t) => (u128::from(t[j]) * a as u128).cmp(&(u128::from(t[i]) * b as u128)),
                    None => std::cmp::Ordering::Equal,
                })
                .then(a.cmp(&b))
                .then(i.cmp(&j))
        });
        let mut remaining = limit;
        for (i, cost) in order {
            if cost <= remaining {
                remaining -= cost;
                keep[i] = true;
            }
        }
        // Drop all unselected residents first, before loading staged winners.
        for (entry, &retain) in self.entries.iter_mut().zip(&keep) {
            if !retain && let Some(payload) = entry.bytes.take() {
                self.stored_bytes -= payload.stored();
                self.evicted_files += 1;
            }
        }
        keep
    }

    /// Access without retaining a second copy of a compressed file.
    pub fn content(&self, index: usize) -> Option<Cow<'_, [u8]>> {
        Some(self.entries.get(index)?.bytes.as_ref()?.content())
    }

    /// Borrow the uncompressed data. Compressed entries keep the decoded
    /// buffer alive for the lifetime of the shared payload after this call.
    pub fn bytes(&self, index: usize) -> Option<&[u8]> {
        Some(self.entries.get(index)?.bytes.as_ref()?.as_slice())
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
        self.scan_graph(paths, rows, forced, threads, read, None)
    }

    pub(crate) fn scan_graph<E: From<ScanError>>(
        &self,
        paths: Vec<PathBuf>,
        rows: Vec<Vec<usize>>,
        forced: &[usize],
        threads: usize,
        read: impl Fn(&Path) -> io::Result<Vec<u8>> + Sync,
        mut spill: Option<&mut Spill<'_, E>>,
    ) -> Result<Refresh, E> {
        if threads == 0 {
            return Err(ScanError::Invalid("threads must be positive").into());
        }
        let n = paths.len();
        let mut current = HashMap::with_capacity(n);
        for (i, path) in paths.iter().enumerate() {
            if current.insert(path.as_path(), i).is_some() {
                return Err(ScanError::Invalid("duplicate path in manifest").into());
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
                return Err(ScanError::Invalid("invalidation outside manifest").into());
            }
            changes[i] = Some(Change::Invalidated);
        }

        let read_one = |(i, path): (usize, PathBuf)| {
            let raw = read(&path)?;
            let size = raw.len();
            let old = self.entries.get(previous[i]);
            let (bytes, change, fresh) = match old.and_then(|entry| entry.bytes.as_ref()) {
                Some(payload) if payload.matches(&raw) => {
                    let invalid = graph.changed(i, &self.graph, &previous);
                    (
                        Arc::clone(payload),
                        invalid.then_some(Change::Invalidated),
                        false,
                    )
                }
                _ => {
                    let reason = match old {
                        None => Change::Added,
                        Some(entry) if entry.bytes.is_none() && entry.size == size => {
                            Change::Invalidated
                        }
                        Some(_) => Change::Modified,
                    };
                    (Arc::new(Payload::new(raw)), Some(reason), true)
                }
            };
            Ok::<_, io::Error>(Scanned {
                path,
                size,
                bytes,
                kind: change,
                fresh,
            })
        };
        let mut entries = Vec::with_capacity(n);
        let mut byte_count = 0;
        let mut stored_bytes = 0;
        let mut evicted_files = 0;
        let staging = spill.is_some();
        let mut accept = |result: io::Result<Scanned>| -> Result<(), E> {
            let i = entries.len();
            let Scanned {
                path,
                size,
                bytes,
                kind,
                fresh,
            } = result.map_err(|err| ScanError::Read(i, err))?;
            if kind.is_some() {
                changes[i] = kind;
            }
            byte_count += size;
            // Reused Arc payloads belong to the previous committed budget. Never
            // duplicate them in scratch storage, even on forced invalidation.
            let staged = match spill.as_mut() {
                Some(store) if fresh => store(i, &bytes)?,
                _ => false,
            };
            let bytes = if staged {
                evicted_files += 1;
                None
            } else {
                stored_bytes += bytes.stored();
                Some(bytes)
            };
            entries.push(Entry {
                path: path.into_boxed_path(),
                size,
                bytes,
            });
            Ok(())
        };
        // Drain results in manifest order. A late I/O error still aborts before
        // the first event. The serial path never buffers a second read result.
        if threads == 1 || n < 2 {
            for item in paths.into_iter().enumerate() {
                accept(read_one(item))?;
            }
        } else {
            let workers = threads.min(n);
            let pool = rayon::ThreadPoolBuilder::new()
                .num_threads(workers)
                .build()
                .map_err(|e| ScanError::Pool(e.to_string()))?;
            if staging {
                scan_staged(&pool, paths, read_one, accept)?;
            } else {
                let width = workers.max(512).min(n);
                let mut items = paths.into_iter().enumerate();
                let mut window = Vec::with_capacity(width);
                let mut results = Vec::with_capacity(width);
                while items.len() != 0 {
                    window.extend(items.by_ref().take(width));
                    pool.install(|| {
                        window
                            .par_drain(..)
                            .map(read_one)
                            .collect_into_vec(&mut results)
                    });
                    for result in results.drain(..) {
                        accept(result)?;
                    }
                }
            }
        }
        let rebuild_ns = self.rebuild_ns.as_ref().map(|costs| {
            previous
                .iter()
                .map(|&i| costs.get(i).copied().unwrap_or(0))
                .collect()
        });
        drop(previous);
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
                evicted_files,
                rebuild_ns,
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
    fn staged_prefix_limits_and_manifest_order() {
        use std::sync::atomic::{AtomicUsize, Ordering::SeqCst};
        let n = 1103;
        let pool = rayon::ThreadPoolBuilder::new()
            .num_threads(4)
            .build()
            .unwrap();
        for (size, bound) in [
            (0, MAX_BATCH_FILES),
            (127, PREFIX_BYTES.div_ceil(127)),
            (PREFIX_BYTES - 1, 2),
            (PREFIX_BYTES, 1),
            (PREFIX_BYTES + 1, 1),
        ] {
            let calls = AtomicUsize::new(0);
            let mut seen = 0;
            scan_staged::<ScanError>(
                &pool,
                paths(n),
                |(i, path)| {
                    calls.fetch_add(1, SeqCst);
                    assert_eq!(path, PathBuf::from(i.to_string()));
                    Ok(Scanned {
                        path,
                        size,
                        bytes: Arc::new(Payload::new(vec![0; size])),
                        kind: Some(Change::Added),
                        fresh: true,
                    })
                },
                |result| {
                    assert!(calls.load(SeqCst) - seen <= bound * pool.current_num_threads());
                    assert_eq!(result.unwrap().path, PathBuf::from(seen.to_string()));
                    seen += 1;
                    Ok(())
                },
            )
            .unwrap();
            assert_eq!((seen, calls.load(SeqCst)), (n, n));
        }
    }

    #[test]
    fn staged_read_errors_abort_at_first_manifest_position() {
        let mut accepted = Vec::new();
        let result = Snapshot::default().scan_graph::<ScanError>(
            paths(1103),
            vec![],
            &[],
            4,
            |path| match path.to_str().unwrap() {
                "600" => Err(io::ErrorKind::PermissionDenied.into()),
                "601" => Err(io::ErrorKind::NotFound.into()),
                _ => Ok(vec![1; 93]),
            },
            Some(&mut |i, _| {
                accepted.push(i);
                Ok(true)
            }),
        );
        assert!(
            matches!(result, Err(ScanError::Read(600, e)) if e.kind() == io::ErrorKind::PermissionDenied)
        );
        assert_eq!(accepted, (0..600).collect::<Vec<_>>());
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
        let Some(Payload::Compressed(packed)) = first.entries[0].bytes.as_deref() else {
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
            first.entries[0].bytes.as_ref().unwrap(),
            next.next.entries[0].bytes.as_ref().unwrap()
        ));
        assert_eq!(first.bytes(1), Some(&[1][..]));
        assert_eq!(next.next.bytes(1), Some(&[2][..]));
        assert_eq!(next.next.byte_count(), 2);
    }

    #[test]
    fn trim_keeps_shared_inputs_and_only_drops_local_payloads() {
        let read = |_: &Path| Ok(vec![1; 10]);
        let edges = [(0, 3), (1, 3), (2, 1), (2, 1)];
        let prior = Snapshot::default()
            .scan_with(paths(4), &edges, &[], 1, read)
            .unwrap()
            .next;
        let mut current = prior
            .scan_with(paths(4), &edges, &[], 4, read)
            .unwrap()
            .next;
        current.trim(21);
        assert_eq!(current.stored_bytes(), 20);
        assert_eq!(current.evicted_files(), 2);
        assert_eq!(current.byte_count(), 40);
        assert!(current.content(0).is_none());
        assert!(current.bytes(2).is_none());
        assert_eq!(current.bytes(3), prior.bytes(3));
        assert_eq!(prior.bytes(2), Some(&[1; 10][..]));
        let next = current.scan_with(paths(4), &edges, &[], 1, read).unwrap();
        assert_eq!(
            next.changed,
            [(0, Change::Invalidated), (2, Change::Invalidated)]
        );
        current.trim(10);
        assert_eq!(current.evicted_files(), 3);
        assert_eq!(current.bytes(3), Some(&[1; 10][..]));
        current.trim(0);
        assert_eq!(current.stored_bytes(), 0);
        assert_eq!(current.evicted_files(), 4);
        assert_eq!(next.next.stored_bytes(), 40);
    }

    #[test]
    fn trim_uses_compressed_cost_and_skips_oversized_entries() {
        let bytes = vec![b'x'; 16384];
        let mut first = Snapshot::default()
            .scan_with(paths(3), &[(2, 1)], &[], 1, |p| {
                Ok(if p == Path::new("0") {
                    bytes.clone()
                } else if p == Path::new("1") {
                    vec![3; 2047]
                } else {
                    vec![]
                })
            })
            .unwrap()
            .next;
        let limit = first.stored_bytes() - 2047;
        assert!(limit < 2047);
        first.trim(limit);
        assert_eq!(first.stored_bytes(), limit);
        assert_eq!(first.evicted_files(), 1);
        assert_eq!(first.content(0).unwrap().as_ref(), bytes);
        assert_eq!(first.bytes(2), Some(&[][..]));
        first.trim(0);
        assert_eq!(first.evicted_files(), 2);
        assert_eq!(first.bytes(2), Some(&[][..]));
    }

    #[test]
    fn measured_density_uses_exact_ratios_and_survives_reordering() {
        let read = |p: &Path| Ok(vec![0; if p == Path::new("1") { 30 } else { 20 }]);
        let mut index = Snapshot::with_timing(true)
            .scan_with(paths(3), &[], &[], 1, read)
            .unwrap()
            .next;
        assert_eq!(index.measurements(), &[0, 0, 0]);
        index.record(0, u64::MAX - 2).unwrap();
        index.record(1, u64::MAX).unwrap();
        index.record(2, u64::MAX - 1).unwrap();
        assert!(index.record(3, 4).is_none());
        let mut order = paths(3);
        order.reverse();
        let mut moved = index.scan_with(order, &[], &[], 1, read).unwrap().next;
        assert_eq!(
            moved.measurements(),
            &[u64::MAX - 1, u64::MAX, u64::MAX - 2]
        );
        moved.trim(30);
        assert!(moved.bytes(0).is_some());
        assert_eq!(moved.evicted_files(), 2);
        assert_eq!(moved.stored_bytes(), 20);
        assert_eq!(index.stored_bytes(), 70);
    }

    proptest! {
        #[test]
        fn arbitrary_budget_never_suppresses_a_change(
            sizes in prop::collection::vec(0usize..64, 1..25),
            limit in 0usize..600,
            edited in any::<u32>(),
        ) {
            let n = sizes.len();
            let read = |p: &Path| p.to_str().unwrap().parse::<usize>().unwrap();
            let mut first = Snapshot::default().scan_with(paths(n), &[], &[], 1, |p| {
                Ok(vec![1; sizes[read(p)]])
            }).unwrap().next;
            first.trim(limit);
            prop_assert!(first.stored_bytes() <= limit);
            prop_assert_eq!(first.byte_count(), sizes.iter().sum::<usize>());
            prop_assert_eq!(first.evicted_files(), (0..n).filter(|&i| first.bytes(i).is_none()).count());
            let next = first.scan_with(paths(n), &[], &[], 1, |p| {
                let i = read(p);
                Ok(vec![if edited & (1 << i) == 0 {1} else {2}; sizes[i]])
            }).unwrap();
            let expected: Vec<_> = (0..n).filter_map(|i| {
                if first.content(i).is_none() {
                    Some((i, Change::Invalidated))
                } else if sizes[i] > 0 && edited & (1 << i) != 0 {
                    Some((i, Change::Modified))
                } else { None }
            }).collect();
            prop_assert_eq!(next.changed, expected);
        }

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
