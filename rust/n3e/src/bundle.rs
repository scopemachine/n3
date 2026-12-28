use crate::{Error, Result};

/// A bundle's bytes at a 4-byte aligned address, where n³ reads them in place (n3.h). What is opened from it borrows it.
#[derive(Clone, Copy, Debug)]
pub struct Bundle<'a>(&'a [u8]);

impl<'a> Bundle<'a> {
    /// `Error::Unsupported` for bytes that are not 4-byte aligned, as the runtime refuses them.
    pub fn new(bytes: &'a [u8]) -> Result<Self> {
        if !(bytes.as_ptr() as usize).is_multiple_of(4) {
            return Err(Error::Unsupported);
        }
        Ok(Self(bytes))
    }

    pub const fn from_aligned<const N: usize>(aligned: &'a Aligned<[u8; N]>) -> Self {
        Self(&aligned.0)
    }

    pub fn bytes(&self) -> &'a [u8] {
        self.0
    }
}

/// Bytes at a 4-byte aligned address: a bundle's home in a static.
#[repr(C, align(4))]
pub struct Aligned<T: ?Sized>(pub T);

/// A file's bytes as a `Bundle<'static>` in the firmware's image, aligned: `n3e::include_bundle!("board.n3b")`.
#[macro_export]
macro_rules! include_bundle {
    ($path:expr) => {{
        static BYTES: $crate::Aligned<[u8; include_bytes!($path).len()]> = $crate::Aligned(*include_bytes!($path));
        $crate::Bundle::from_aligned(&BYTES)
    }};
}
