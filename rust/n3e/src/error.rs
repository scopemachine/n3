use core::fmt;

use crate::sys::*;

/// A call the runtime refused, with nothing changed (n3.h): one variant per `N3_ERR_*`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[cfg_attr(feature = "defmt", derive(defmt::Format))]
pub enum Error {
    Bundle,
    Unsupported,
    Missing,
    Buffer,
    Message,
    Ignored,
    Argument,
    State,
    Front,
    /// A code n3.h does not name.
    Other(i32),
}

pub type Result<T, E = Error> = core::result::Result<T, E>;

const NAMED: [(Error, i32, &str, &str); 9] = [
    (Error::Bundle, N3_ERR_BUNDLE, "N3_ERR_BUNDLE", "damaged or inconsistent bundle"),
    (Error::Unsupported, N3_ERR_UNSUPPORTED, "N3_ERR_UNSUPPORTED", "valid, but beyond this runtime or this target"),
    (Error::Missing, N3_ERR_MISSING, "N3_ERR_MISSING", "the bundle has no such section"),
    (Error::Buffer, N3_ERR_BUFFER, "N3_ERR_BUFFER", "a caller's buffer is too small"),
    (Error::Message, N3_ERR_MESSAGE, "N3_ERR_MESSAGE", "malformed message"),
    (Error::Ignored, N3_ERR_IGNORED, "N3_ERR_IGNORED", "a well-formed message this receiver does not use"),
    (Error::Argument, N3_ERR_ARGUMENT, "N3_ERR_ARGUMENT", "an argument the call does not take"),
    (Error::State, N3_ERR_STATE, "N3_ERR_STATE", "a state never started, or overwritten"),
    (Error::Front, N3_ERR_FRONT, "N3_ERR_FRONT", "a front's step failed, or gave a unit outside its port's range"),
];

impl Error {
    pub fn from_code(code: i32) -> Self {
        NAMED.iter().find(|n| n.1 == code).map_or(Error::Other(code), |n| n.0)
    }

    pub fn code(self) -> i32 {
        match self {
            Error::Other(code) => code,
            named => NAMED.iter().find(|n| n.0 == named).map_or(0, |n| n.1),
        }
    }

    /// A C call's result: its non-negative value, or the error its negative code names.
    pub(crate) fn check(code: i32) -> Result<i32> {
        if code < 0 {
            Err(Self::from_code(code))
        } else {
            Ok(code)
        }
    }
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match NAMED.iter().find(|n| n.0 == *self) {
            Some((_, _, name, meaning)) => write!(f, "{name}: {meaning}"),
            None => write!(f, "n3 error {}", self.code()),
        }
    }
}

impl core::error::Error for Error {}
