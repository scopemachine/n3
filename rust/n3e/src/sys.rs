//! The C runtime itself, built for the target, as n3.h declares it. Its safe face is the rest of this crate, whose
//! wrappers are added as a firmware needs them: here is what has none yet.
#![allow(non_camel_case_types, non_upper_case_globals, non_snake_case)]

include!(concat!(env!("OUT_DIR"), "/bindings.rs"));
include!(concat!(env!("OUT_DIR"), "/device_bytes.rs"));

/// Each public struct's [size, alignment] in Rust and as the C compiler laid it out, which the binding's tests compare.
pub mod layout {
    include!(concat!(env!("OUT_DIR"), "/layout.rs"));
}
