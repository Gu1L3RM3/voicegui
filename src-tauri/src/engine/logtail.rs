//! The end of the engine error output, kept in memory to show when something fails.

use std::collections::VecDeque;

pub struct LogTail {
    bytes: VecDeque<u8>,
    capacity: usize,
    /// The start of the buffer fell in the middle of a line.
    partial_start: bool,
}

impl LogTail {
    pub fn new(capacity: usize) -> Self {
        Self {
            bytes: VecDeque::new(),
            capacity,
            partial_start: false,
        }
    }

    pub fn push(&mut self, chunk: &[u8]) {
        self.bytes.extend(chunk);
        let excess = self.bytes.len().saturating_sub(self.capacity);
        if excess > 0 {
            self.partial_start = self.bytes[excess - 1] != b'\n';
            self.bytes.drain(..excess);
        }
    }

    /// Stored text; after a cut, it starts at a whole line.
    pub fn text(&self) -> String {
        let (front, back) = self.bytes.as_slices();
        let bytes = [front, back].concat();
        let mut start = 0;
        if self.partial_start {
            // If there is no other line after it, showing the piece beats showing nothing.
            if let Some(end) = bytes.iter().position(|&b| b == b'\n') {
                if end + 1 < bytes.len() {
                    start = end + 1;
                }
            }
        }
        String::from_utf8_lossy(&bytes[start..]).into_owned()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keeps_everything_that_fits() {
        let mut tail = LogTail::new(100);
        tail.push(b"one\n");
        tail.push(b"two\n");
        assert_eq!(tail.text(), "one\ntwo\n");
    }

    #[test]
    fn drops_the_oldest_bytes_and_starts_on_a_whole_line() {
        let mut tail = LogTail::new(12);
        tail.push(b"first\nsecond\nend\n");
        assert_eq!(tail.text(), "second\nend\n");
        tail.push(b"x\n");
        assert_eq!(tail.text(), "end\nx\n");
    }

    #[test]
    fn a_single_huge_line_is_still_shown_partially() {
        let mut tail = LogTail::new(8);
        tail.push(&[b'a'; 10_000]);
        assert_eq!(tail.text(), "aaaaaaaa");
        assert!(tail.bytes.len() <= 8);
    }

    #[test]
    fn invalid_utf8_does_not_fail() {
        let mut tail = LogTail::new(16);
        tail.push(b"ok \xff end");
        assert!(tail.text().starts_with("ok "));
        assert!(tail.text().ends_with(" end"));
    }
}
