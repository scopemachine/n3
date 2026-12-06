//! Vector cases run through n3-sys with no allocation, so a board runs them as the host does. A plug-in's case
//! (front.md, 5 and 6): its blob opens, and its inputs, run in order from one fresh state, give its units bit for bit.
#![no_std]

use core::ffi::CStr;

use n3_sys::*;

const SCRATCH: usize = 4096;
const MAX_STATE: usize = N3_MAX_FRONT_STATE as usize;
const MAX_UNITS: usize = N3_MAX_UNITS as usize;

/// Where a case failed.
#[derive(Debug, PartialEq, Eq)]
pub enum Failure {
    /// The blob is not at a 4-byte aligned address: n³ reads it in place (n3.h).
    Unaligned,
    /// The plug-in refused the blob, with this code.
    Open(i32),
    /// It declared more ports, units, state or scratch than a node holds.
    Declared,
    /// The inputs or the units are not whole steps of what it declared.
    Shape,
    Start(i32),
    Run {
        step: usize,
        code: i32,
    },
    Differ {
        step: usize,
    },
}

/// What a case needs besides its bytes, kept by the caller: a static on a board.
pub struct Work {
    front: n3_front_t,
    scratch: [u8; SCRATCH],
    state_a: [u8; MAX_STATE],
    state_b: [u8; MAX_STATE],
    units: [i32; MAX_UNITS],
}

impl Work {
    pub const fn new() -> Self {
        // SAFETY: plain C data whose all-zero value is valid: integers, arrays and a NULL plug-in pointer.
        unsafe { core::mem::zeroed() }
    }
}

impl Default for Work {
    fn default() -> Self {
        Self::new()
    }
}

/// The plug-in of this name and version among those the runtime offers.
pub fn offered(name: &str, version: u16) -> Option<&'static n3_front_plugin_t> {
    // SAFETY: the shipped set is a constant of the C runtime: `count` entries, each with a NUL-terminated name.
    let plugins = unsafe { &*core::ptr::addr_of!(n3_standard_plugins) };
    (0..plugins.count as usize)
        .map(|i| unsafe { &**plugins.list.add(i) })
        .find(|p| p.version == version && unsafe { CStr::from_ptr(p.name) }.to_bytes() == name.as_bytes())
}

/// Runs one case and returns its steps. `units` holds every step's units as little-endian int32, in declared order.
pub fn plugin_case(
    plugin: &'static n3_front_plugin_t,
    blob: &[u8],
    inputs: &[u8],
    units: &[u8],
    work: &mut Work,
) -> Result<usize, Failure> {
    if blob.as_ptr() as usize % 4 != 0 {
        return Err(Failure::Unaligned);
    }
    let open = plugin.open.ok_or(Failure::Open(N3_ERR_UNSUPPORTED))?;
    // SAFETY: as Work::new.
    work.front = unsafe { core::mem::zeroed() };
    let front = &mut work.front;
    let params_len = core::mem::size_of_val(&front.params);
    // SAFETY: params and declared are the front's own, of the sizes given; the blob outlives the front.
    let code = unsafe {
        open(
            front.params.as_mut_ptr().cast(),
            params_len,
            blob.as_ptr(),
            blob.len(),
            &mut front.declared,
        )
    };
    if code != N3_OK {
        return Err(Failure::Open(code));
    }
    let declared = &front.declared;
    let n_ports = declared.n_ports as usize;
    if n_ports > declared.ports.len()
        || declared.state_bytes as usize > MAX_STATE
        || declared.scratch_bytes as usize > SCRATCH
    {
        return Err(Failure::Declared);
    }
    let total: usize = declared.ports[..n_ports].iter().map(|p| p.units as usize).sum();
    if total > MAX_UNITS {
        return Err(Failure::Declared);
    }
    front.plugin = plugin;
    front.units = total as u16;

    let input_bytes = declared.in_h as usize * declared.in_w as usize * declared.in_c as usize;
    let unit_bytes = total * 4;
    if input_bytes == 0 || inputs.len() % input_bytes != 0 {
        return Err(Failure::Shape);
    }
    let steps = inputs.len() / input_bytes;
    if steps == 0 || units.len() != steps * unit_bytes {
        return Err(Failure::Shape);
    }

    // SAFETY: the state buffer holds MAX_STATE bytes, at least the declared state bytes.
    let code = unsafe { n3_front_start(&work.front, work.state_a.as_mut_ptr(), MAX_STATE) };
    if code != N3_OK {
        return Err(Failure::Start(code));
    }
    for (step, (input, expected)) in inputs
        .chunks_exact(input_bytes)
        .zip(units.chunks_exact(unit_bytes))
        .enumerate()
    {
        let (before, after) = if step % 2 == 0 {
            (&work.state_a, &mut work.state_b)
        } else {
            (&work.state_b, &mut work.state_a)
        };
        // SAFETY: every buffer is of the size n3_front_run reads or writes, which the checks above bound.
        let code = unsafe {
            n3_front_run(
                &work.front,
                input.as_ptr(),
                work.scratch.as_mut_ptr(),
                SCRATCH,
                before.as_ptr(),
                after.as_mut_ptr(),
                work.units.as_mut_ptr(),
            )
        };
        if code != N3_OK {
            return Err(Failure::Run { step, code });
        }
        let same = expected
            .chunks_exact(4)
            .zip(&work.units)
            .all(|(e, u)| i32::from_le_bytes([e[0], e[1], e[2], e[3]]) == *u);
        if !same {
            return Err(Failure::Differ { step });
        }
    }
    Ok(steps)
}
