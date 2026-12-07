//! n³'s runtime from Rust: the C runtime's public face, as `n3.runtime` is in Python, safe and without allocation, so a
//! board's firmware and a host tool write the same code. `n3-sys` underneath is the binding, as `n3._native` is.
//!
//! What a part was opened from must outlive it, as n3.h asks, and the compiler holds it to that:
//!
//! ```compile_fail,E0597
//! let graph = n3::Plugins::standard().find("graph", 1).unwrap();
//! let front = {
//!     let blob = n3::Aligned([0u8; 64]);
//!     n3::Front::open(graph, n3::Bundle::new(&blob.0).unwrap())
//! }; // the blob is dropped here while the front still borrows it
//! # let _ = front;
//! ```
#![no_std]

mod bundle;
mod device;
mod error;
mod front;
mod plugin;

pub use bundle::{Aligned, Bundle};
pub use device::{Acting, Device, DeviceRoom, Feedback, Input, Output, Scope, Tick};
pub use error::{Error, Result};
pub use front::{Front, Port, Room, Run};
pub use plugin::{Plugin, Plugins};
