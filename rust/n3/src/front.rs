use core::marker::PhantomData;

use n3_sys::*;

use crate::{Bundle, Error, Plugin, Result};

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

/// A plug-in's front opened from its blob alone (front.md, 5): its declarations as the plug-in gives them. It borrows
/// the blob, which its parameters point into.
pub struct Front<'a> {
    raw: n3_front_t,
    ports: [Port; MAX_PORTS],
    _blob: PhantomData<&'a [u8]>,
}

impl<'a> Front<'a> {
    /// `Error::Unsupported` for a front that keeps a state its plug-in cannot start, or that keeps a state larger
    /// than this room holds; the plug-in's own refusal otherwise (`Error::Bundle` for a malformed blob).
    pub fn open(plugin: Plugin, blob: Bundle<'a>) -> Result<Self> {
        let open = plugin.0.open.ok_or(Error::Unsupported)?;
        // SAFETY: plain C data whose all-zero value is valid: integers, arrays and NULL pointers.
        let mut raw: n3_front_t = unsafe { core::mem::zeroed() };
        let bytes = blob.bytes();
        // SAFETY: params and declared are the front's own, of the sizes given; the blob outlives the front ('a).
        let code = unsafe {
            open(
                raw.params.as_mut_ptr().cast(),
                size_of_val(&raw.params),
                bytes.as_ptr(),
                bytes.len(),
                &mut raw.declared,
            )
        };
        Error::check(code)?;
        let declared = &raw.declared;
        let n_ports = declared.n_ports as usize;
        if n_ports > MAX_PORTS || declared.state_bytes as usize > MAX_STATE {
            return Err(Error::Unsupported);
        }
        if declared.state_bytes != 0 && plugin.0.start.is_none() {
            return Err(Error::Unsupported);
        }
        let mut ports = [Port::default(); MAX_PORTS];
        for (port, d) in ports.iter_mut().zip(&declared.ports[..n_ports]) {
            *port = Port { id: d.port_id, units: d.units, largest: d.largest };
        }
        let units: usize = ports.iter().map(|p| p.units as usize).sum();
        if units > MAX_UNITS {
            return Err(Error::Unsupported);
        }
        raw.plugin = plugin.0;
        raw.units = units as u16;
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
