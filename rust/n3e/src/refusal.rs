use core::fmt;

use crate::sys::*;
use crate::Error;

/// A bundle or a snapshot the runtime refused, with nothing changed: the error, and where it stopped (arithmetic.md, 16h
/// and 16i). `?` takes it as its `Error` where that is all a caller returns.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[cfg_attr(feature = "defmt", derive(defmt::Format))]
pub struct Refusal {
    pub error: Error,
    /// What was checked when it stopped.
    pub at: At,
    /// The part checked, by its row in the bundle's DEVICE section, or the reward, by its place; None when it was neither.
    pub part: Option<u8>,
    /// The byte of the bundle or the snapshot where what was checked starts.
    pub offset: u32,
}

/// What a call checked when it refused: one variant per `N3_AT_*`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[cfg_attr(feature = "defmt", derive(defmt::Format))]
pub enum At {
    /// The call itself: a block short or not aligned, a device not open.
    Call,
    /// A bundle's head and its table of sections.
    Head,
    Device,
    Part,
    Wiring,
    Health,
    Memory,
    /// A snapshot that did not arrive whole.
    Seal,
    Version,
    /// A snapshot of another bundle.
    Fingerprint,
    Shape,
    Reader,
    Days,
    Reward,
    /// A place n3.h does not name.
    Other(u8),
}

const PLACES: [(At, i32, &str); 14] = [
    (At::Call, N3_AT_CALL, "the call"),
    (At::Head, N3_AT_HEAD, "the bundle's head"),
    (At::Device, N3_AT_DEVICE, "its DEVICE section"),
    (At::Part, N3_AT_PART, "a part"),
    (At::Wiring, N3_AT_WIRING, "the reader an output, a feedback source or a reward names"),
    (At::Health, N3_AT_HEALTH, "health's settings"),
    (At::Memory, N3_AT_MEMORY, "the memory laid out"),
    (At::Seal, N3_AT_SEAL, "its seal: it did not arrive whole"),
    (At::Version, N3_AT_VERSION, "its version"),
    (At::Fingerprint, N3_AT_FINGERPRINT, "its fingerprint: another bundle's"),
    (At::Shape, N3_AT_SHAPE, "its scope, length, readers or views"),
    (At::Reader, N3_AT_READER, "a reader"),
    (At::Days, N3_AT_DAYS, "its days"),
    (At::Reward, N3_AT_REWARD, "a reward, or the critic that judges it"),
];

impl At {
    fn from_c(at: u8) -> Self {
        PLACES.iter().find(|place| place.1 == i32::from(at)).map_or(At::Other(at), |place| place.0)
    }
}

impl Refusal {
    /// A call that says where it refuses: `call` is given the record it fills.
    pub(crate) fn check(call: impl FnOnce(*mut n3_refusal_t) -> i32) -> Result<(), Self> {
        let mut c = n3_refusal_t { refusal_bytes: size_of::<n3_refusal_t>() as u16, at: 0, part: 0, offset: 0 };
        Error::check(call(&mut c)).map(drop).map_err(|error| Self {
            error,
            at: At::from_c(c.at),
            part: (i32::from(c.part) != N3_NO_PART).then_some(c.part),
            offset: c.offset,
        })
    }
}

impl From<Refusal> for Error {
    fn from(refusal: Refusal) -> Self {
        refusal.error
    }
}

impl fmt::Display for Refusal {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}; it checked ", self.error)?;
        match (self.at, PLACES.iter().find(|place| place.0 == self.at)) {
            (At::Other(at), _) => write!(f, "place {at}")?,
            (_, place) => f.write_str(place.map_or("", |place| place.2))?,
        }
        if let Some(part) = self.part {
            write!(f, ", number {part}")?;
        }
        write!(f, " (byte {})", self.offset)
    }
}

impl core::error::Error for Refusal {}
