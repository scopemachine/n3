//! n³'s runtime from Rust: the C runtime's public face, as `n3e.runtime` is in Python, safe and without allocation, so a
//! board's firmware and a host tool write the same code. [`sys`] underneath is the binding, as `n3e._native` is.
//!
//! What a part was opened from must outlive it, as n3.h asks, and the compiler holds it to that:
//!
//! ```compile_fail,E0597
//! let front = {
//!     let blob = n3e::Aligned([0u8; 64]);
//!     n3e::Front::open(c"graph", 2, n3e::Bundle::new(&blob.0).unwrap())
//! }; // the blob is dropped here while the front still borrows it
//! # let _ = front;
//! ```
#![no_std]

mod bundle;
mod device;
mod error;
mod front;
mod refusal;
pub mod sys;
mod tick;

pub use bundle::{Aligned, Bundle};
pub use device::{Act, Device, DeviceRoom, Feedback, Input, Output, Reward, Scope};
pub use error::{Error, Result};
pub use front::{Front, Port, Room, Run};
pub use refusal::{At, Refusal};
pub use tick::{Acting, Part, ReaderReport, Tick, ViewReport, WindowLine};

/// The bytes of the device's block, from the project's `devices.bytes` for the device the build names (`N3_PROJECT`, the
/// absolute path of its n3.toml, and `N3_DEVICE`); 0 when none is named (deployment.md, "A device's block").
pub const DEVICE_BYTES: usize = crate::sys::N3_DEVICE_BYTES;

/// The `u64` words a block of `bytes` takes, for a static block: `[0u64; n3e::block_words(n3e::DEVICE_BYTES)]`.
pub const fn block_words(bytes: usize) -> usize {
    bytes.div_ceil(8)
}

/// The README's example, compiled with the documentation's tests.
#[cfg(doctest)]
#[doc = include_str!("../README.md")]
struct Readme;
