use rayon::prelude::*;

/// A caller-owned pool for scanning consecutive windows. Results retain only
/// the input lifetime. No source, callback or task survives a completed map.
pub struct BatchPool(rayon::ThreadPool);

impl BatchPool {
    pub fn new(threads: usize) -> Result<Self, String> {
        if threads == 0 {
            return Err("threads must be positive".into());
        }
        rayon::ThreadPoolBuilder::new()
            .num_threads(threads)
            .build()
            .map(Self)
            .map_err(|e| e.to_string())
    }

    pub fn map<'a, T: Send>(
        &self,
        sources: &[&'a str],
        operation: impl Fn(&'a str) -> T + Sync + Send,
    ) -> Vec<T> {
        if sources.len() <= 1 {
            return sources.iter().copied().map(operation).collect();
        }
        self.0
            .install(|| sources.par_iter().copied().map(operation).collect())
    }
}

/// Map independent files in input order. No global pool or process-wide settings.
pub fn ordered_map<'a, T: Send>(
    sources: &[&'a str],
    threads: usize,
    operation: impl Fn(&'a str) -> T + Sync + Send,
) -> Result<Vec<T>, String> {
    if threads == 0 {
        return Err("threads must be positive".into());
    }
    if threads == 1 || sources.len() <= 1 {
        return Ok(sources.iter().copied().map(operation).collect());
    }
    Ok(BatchPool::new(threads.min(sources.len()))?.map(sources, operation))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn windows_can_borrow_independent_inputs() {
        assert!(BatchPool::new(0).is_err());
        let pool = BatchPool::new(3).unwrap();
        for size in [0, 31, 1, 32, 2] {
            let data: Vec<_> = (0..size).map(|i| format!("🦀 {i}")).collect();
            let sources: Vec<_> = data.iter().map(String::as_str).collect();
            assert_eq!(pool.map(&sources, |s| s), sources);
        }
    }

    #[test]
    fn keeps_order() {
        let input = ["two", "", "a", "🦀", "two"];
        assert_eq!(ordered_map(&input, 3, str::len).unwrap(), [3, 0, 1, 4, 3]);
        assert!(ordered_map(&input, 0, str::len).is_err());
    }
}
