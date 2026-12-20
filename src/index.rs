//! Immutable, in-process snapshots of complete file manifests.
//! All comparisons are byte-exact. No timestamps, hash collisions or AST aliasing.
use rayon::prelude::*;
use std::collections::{HashMap, HashSet, VecDeque};
use std::io;
use std::path::{Path, PathBuf};
use std::sync::Arc;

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

struct Entry {
    path: PathBuf,
    bytes: Arc<Vec<u8>>,
    dependencies: Vec<PathBuf>,
}

/// All paths refer to the last successful update, in manifest order.
#[derive(Default)]
pub struct Snapshot {
    entries: Vec<Entry>,
    byte_count: usize,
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
        if threads == 0 {
            return Err(ScanError::Invalid("threads must be positive"));
        }
        let n = paths.len();
        let current: HashSet<_> = paths.iter().collect();
        if current.len() != n {
            return Err(ScanError::Invalid("duplicate path in manifest"));
        }
        let removed = self
            .entries
            .iter()
            .filter(|e| !current.contains(&e.path))
            .map(|e| e.path.clone())
            .collect();
        let mut dependencies = vec![Vec::new(); n];
        let mut users = vec![Vec::new(); n];
        let mut changes = vec![None; n];
        for &(user, dependency) in edges {
            if user >= n || dependency >= n {
                return Err(ScanError::Invalid("dependency outside manifest"));
            }
            dependencies[user].push(paths[dependency].clone());
            users[dependency].push(user);
        }
        for &i in forced {
            if i >= n {
                return Err(ScanError::Invalid("invalidation outside manifest"));
            }
            changes[i] = Some(Change::Invalidated);
        }
        let previous: HashMap<_, _> = self.entries.iter().map(|e| (&e.path, e)).collect();
        let read_one = |path: &PathBuf| {
            let raw = read(path)?;
            let (bytes, change) = match previous.get(path) {
                Some(old) if *old.bytes == raw => (Arc::clone(&old.bytes), None),
                Some(_) => (Arc::new(raw), Some(Change::Modified)),
                None => (Arc::new(raw), Some(Change::Added)),
            };
            Ok::<_, io::Error>((bytes, change))
        };
        // Indexed collect preserves input order even when I/O finishes out of order.
        let reads: Vec<_> = if threads == 1 || n < 2 {
            paths.iter().map(read_one).collect()
        } else {
            let pool = rayon::ThreadPoolBuilder::new()
                .num_threads(threads.min(n))
                .build()
                .map_err(|e| ScanError::Pool(e.to_string()))?;
            pool.install(|| paths.par_iter().map(read_one).collect())
        };
        let mut entries = Vec::with_capacity(n);
        let mut byte_count = 0;
        let mut queue = VecDeque::new();
        for (i, (path, result)) in paths.into_iter().zip(reads).enumerate() {
            let (bytes, kind) = result.map_err(|e| ScanError::Read(i, e))?;
            let mut deps = std::mem::take(&mut dependencies[i]);
            deps.sort_unstable();
            deps.dedup();
            if kind.is_some() {
                changes[i] = kind;
            } else if previous
                .get(&path)
                .is_some_and(|old| old.dependencies != deps)
            {
                changes[i] = Some(Change::Invalidated);
            }
            if changes[i].is_some() {
                queue.push_back(i);
            }
            byte_count += bytes.len();
            entries.push(Entry {
                path,
                bytes,
                dependencies: deps,
            });
        }
        // Changed nodes are visited once, even in circular import graphs.
        while let Some(index) = queue.pop_front() {
            for &user in &users[index] {
                if changes[user].is_none() {
                    changes[user] = Some(Change::Invalidated);
                    queue.push_back(user);
                }
            }
        }
        let changed = changes
            .into_iter()
            .enumerate()
            .filter_map(|(i, kind)| kind.map(|k| (i, k)))
            .collect();
        Ok(Refresh {
            next: Snapshot {
                entries,
                byte_count,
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
