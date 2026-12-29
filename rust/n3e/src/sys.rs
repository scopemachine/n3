//! The C runtime itself, built for the target, as n3.h declares it. Its safe face is the rest of this crate, which has all
//! that is `@stable` there: here are the experimental calls without a wrapper too, on [`crate::Device::as_ptr`].
#![allow(non_camel_case_types, non_upper_case_globals, non_snake_case)]

include!(concat!(env!("OUT_DIR"), "/bindings.rs"));
include!(concat!(env!("OUT_DIR"), "/device_bytes.rs"));

/// Each public struct's [size, alignment] in Rust and as the C compiler laid it out, which the binding's tests compare.
pub mod layout {
    include!(concat!(env!("OUT_DIR"), "/layout.rs"));
}
