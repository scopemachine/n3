# n³

A flexible and efficient engine for local adaptive systems: small devices, machines and robots that learn what their person
wants from a few presses of a button, where the sensors are. No cloud, no training run, and a report that names a broken sensor.

You describe what the device senses, what it decides and what feedback it gets in one file. n³ builds the rest, and the same
result runs on your computer and on a microcontroller, bit for bit.

```
pip install n3e
n3 new lamp            # a small project: a lamp that learns when you want it on
n3 try lamp/n3.toml    # played on this computer: right before teaching, after, and after a restart
n3 build lamp/n3.toml  # the folder a firmware compiles, n³'s C included
```

**[The guide](https://github.com/scopemachine/n3/blob/main/docs/guide.md)** builds a whole project step by step, from a sensor
to the firmware, and is enough alone, for a person or for a language model asked to use n³.

- **When it fits:** several sensors or outputs, a rule nobody can write down, a broken sensor that must be noticed, or the same
  behaviour on many boards. For one sensor and one threshold, a few lines of ordinary code are simpler.
- **What it needs:** Python 3.11 or newer. On Linux with glibc (x86-64 and 64-bit ARM) nothing else; elsewhere, installing
  compiles n³'s C, so it needs `gcc` and `make`, and is not tested. A project with C of its own needs `gcc` everywhere.
- **Where it stands:** unstable until 1.0. A 0.N release promises nothing to the next one, so pin the version you use.

Apache-2.0. [The project's page](https://labs.scopemachine.com/projects/n3); [source, specification and issues](https://github.com/scopemachine/n3).
