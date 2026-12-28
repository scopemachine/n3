use core::ffi::CStr;
use core::marker::PhantomData;
use core::ptr::addr_of;

use crate::sys::*;

use crate::{Bundle, Error, Result};

const MAX_PORTS: usize = N3_MAX_PORTS as usize;
/* The room's state buffers: a front whose state is larger than this is refused when it opens. The C runtime
 * holds no cap of its own; a node lays the state out from the bundle. */
const MAX_STATE: usize = 8192;
/* The units a room holds, four bytes each: a front of more is refused when it opens. A node (n3.h) takes N3_MAX_UNITS. */
const MAX_UNITS: usize = 256;
const SCRATCH: usize = 4096; /* the largest scratch a front a room serves may declare */

/// What a front declares for one port (front.md, 2).
#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
#[cfg_attr(feature = "defmt", derive(defmt::Format))]
pub struct Port {
    pub id: u8,
    pub units: u16,
    /// The largest value a unit can take.
    pub largest: u32,
}

/// The cores this build of the runtime has, which its bundles may name beside n³'s operations: built from the folder
/// `n3 build` wrote for a device (N3_BUILT), those of its intakes; else none.
pub(crate) fn cores() -> *const n3_cores_t {
    addr_of!(n3_cores)
}

/// A front opened from its blob alone (front.md, 5) and what it declares. It borrows the blob, which it points into.
pub struct Front<'a> {
    raw: n3_front_t,
    ports: [Port; MAX_PORTS],
    _blob: PhantomData<&'a [u8]>,
}

impl<'a> Front<'a> {
    /// `name` and `version` are of what it runs: `c"graph"`, 2 for n³'s operations, or a core of this build's.
    /// `Error::Unsupported` for another, or for a front whose state or units are more than a `Room` holds;
    /// `Error::Bundle` for a malformed blob.
    pub fn open(name: &CStr, version: u16, blob: Bundle<'a>) -> Result<Self> {
        // SAFETY: plain C data whose all-zero value is valid: integers, arrays and NULL pointers.
        let mut raw: n3_front_t = unsafe { core::mem::zeroed() };
        let bytes = blob.bytes();
        // SAFETY: the name ends in a zero byte; the blob is aligned (Bundle) and outlives the front ('a).
        let code =
            unsafe { n3_front_from_blob(&mut raw, name.as_ptr(), version, bytes.as_ptr(), bytes.len(), cores()) };
        Error::check(code)?;
        let declared = &raw.declared;
        let n_ports = declared.n_ports as usize;
        if n_ports > MAX_PORTS || declared.state_bytes as usize > MAX_STATE || raw.units as usize > MAX_UNITS {
            return Err(Error::Unsupported);
        }
        let mut ports = [Port::default(); MAX_PORTS];
        for (port, d) in ports.iter_mut().zip(&declared.ports[..n_ports]) {
            *port = Port { id: d.port_id, units: d.units, largest: d.largest };
        }
        Ok(Self { raw, ports, _blob: PhantomData })
    }

    pub fn ports(&self) -> &[Port] {
        &self.ports[..self.raw.declared.n_ports as usize]
    }

    /// Units of all ports together, in declared order.
    pub fn units(&self) -> usize {
        self.raw.units as usize
    }

    /// Bytes of one input: in_h × in_w × in_c.
    pub fn input_bytes(&self) -> usize {
        let d = &self.raw.declared;
        d.in_h as usize * d.in_w as usize * d.in_c as usize
    }

    pub fn state_bytes(&self) -> usize {
        self.raw.declared.state_bytes as usize
    }

    pub fn scratch_bytes(&self) -> usize {
        self.raw.declared.scratch_bytes as usize
    }

    pub fn cost(&self) -> u32 {
        self.raw.declared.cost
    }
}

/// The memory a run steps in: a front's scratch (`SCRATCH`), two states and the units, about 5.6 KB. The
/// caller owns it, a static on a board, so nothing this size moves; one room serves any number of runs in turn.
pub struct Room {
    scratch: [u8; SCRATCH],
    states: [[u8; MAX_STATE]; 2],
    units: [i32; MAX_UNITS],
}

impl Room {
    pub const fn new() -> Self {
        Self { scratch: [0; SCRATCH], states: [[0; MAX_STATE]; 2], units: [0; MAX_UNITS] }
    }
}

impl Default for Room {
    fn default() -> Self {
        Self::new()
    }
}

/// A front run on inputs in order from a fresh state (front.md, 6), in a room it borrows.
pub struct Run<'f, 'a, 'r> {
    front: &'f Front<'a>,
    room: &'r mut Room,
    current: usize,
}

impl<'f, 'a, 'r> Run<'f, 'a, 'r> {
    /// `Error::Buffer` for a front whose scratch is beyond a device's.
    pub fn new(front: &'f Front<'a>, room: &'r mut Room) -> Result<Self> {
        if front.scratch_bytes() > SCRATCH {
            return Err(Error::Buffer);
        }
        let mut run = Self { front, room, current: 0 };
        run.restart()?;
        Ok(run)
    }

    /// A fresh state again.
    pub fn restart(&mut self) -> Result<()> {
        self.current = 0;
        // SAFETY: the state holds MAX_STATE bytes, at least the declared state bytes (Front::open).
        Error::check(unsafe { n3_front_start(&self.front.raw, self.room.states[0].as_mut_ptr(), MAX_STATE) }).map(drop)
    }

    /// One input's units, every port in declared order. `Error::Argument` for an input of another length; a refused
    /// step keeps the state it started from.
    pub fn step(&mut self, input: &[u8]) -> Result<&[i32]> {
        if input.len() != self.front.input_bytes() {
            return Err(Error::Argument);
        }
        let Room { scratch, states: [a, b], units } = &mut *self.room;
        let (before, after) = if self.current == 0 { (a, b) } else { (b, a) };
        // SAFETY: every buffer is of the size n3_front_run reads or writes, which Front::open and Run::new bound.
        let code = unsafe {
            n3_front_run(
                &self.front.raw,
                input.as_ptr(),
                0, // no tick is skipped between inputs run in order
                scratch.as_mut_ptr(),
                SCRATCH,
                before.as_ptr(),
                after.as_mut_ptr(),
                units.as_mut_ptr(),
            )
        };
        Error::check(code)?;
        self.current ^= 1;
        Ok(&self.room.units[..self.front.units()])
    }

    /// The state the next step starts from (the front's declared state bytes).
    pub fn state(&self) -> &[u8] {
        &self.room.states[self.current][..self.front.state_bytes()]
    }
}
