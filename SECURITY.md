# Security

Report a security problem privately, through GitHub's "Report a vulnerability" on this repository's Security tab, or
by email to dev@scopemachine.com. Please do not open a public issue for it.

What to expect: n³ has not had its hardening phase yet. Signed bundles and authenticated messages are on the roadmap,
not in the code: a device trusts the bundle it is flashed with, and a message from another device (experimental)
carries nothing that proves who sent it. Inputs are checked at every boundary and damaged bundles, snapshots and
feedback are fuzzed; a way past those checks (a bundle or input that crashes a device, reads or writes out of bounds,
or makes it tick wrongly without being refused) is exactly what we want to hear about.
